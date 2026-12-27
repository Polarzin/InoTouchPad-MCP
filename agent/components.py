"""Portable groups of native controls, their tag bindings, and image resources."""
from __future__ import annotations

import base64
import json
from pathlib import Path
import re

from reader import property_candidates


RESOURCE_PROPERTIES = {"iconName", "pixmapName"}
REFERENCE = re.compile(r"([^(),#]+)#(-?\d+)%([0-9]+)")


def _project():
    # Lazy import: project is also the CLI entry point and owns native writing.
    import project
    return project


def _encode(value):
    if isinstance(value, bytes):
        return {"$binary": base64.b64encode(value).decode("ascii")}
    if isinstance(value, dict):
        return {key: _encode(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_encode(item) for item in value]
    return value


def _decode(value):
    if isinstance(value, dict):
        if set(value) == {"$binary"}:
            return base64.b64decode(value["$binary"], validate=True)
        return {key: _decode(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_decode(item) for item in value]
    return value


def _properties(data):
    """Exclude candidates inside opaque QByteArray payloads."""
    candidates = property_candidates(data or b"")
    opaque = [item for item in candidates if item["variant_type"] == 12]
    return {item["key"]: item["value"] for item in candidates if not any(
        other["offset"] < item["offset"] < other["end"] for other in opaque)}


def _resource_path(directory: Path, name: str) -> Path:
    if not name or Path(name).name != name or "/" in name or "\\" in name:
        raise ValueError(f"Image resource must be a file name: {name!r}")
    return directory / "images" / name


def _local_address(connection, tag: dict) -> str:
    """Give cloned local scalars their own native LB/LW storage."""
    match = re.fullmatch(r"(LB|LW)\s+(\d+)", tag["Address"])
    if not match:
        raise ValueError(f"Local address {tag['Address']!r} requires an explicit tag_map")
    family = match[1]
    width = 1 if family == "LB" else max(1, (int(tag["Length"]) + 1) // 2)
    occupied = []
    for row in connection.execute("SELECT Address,Length,ArrayCount FROM Tags WHERE ConnectionId=0"):
        other = re.fullmatch(r"(LB|LW)\s+(\d+)", row["Address"] or "")
        if other and other[1] == family:
            size = 1 if family == "LB" else max(1, (int(row["Length"]) + 1) // 2)
            occupied.append((int(other[2]), int(other[2]) + size * int(row["ArrayCount"])))
    address = 0
    for start, end in sorted(occupied):
        if address + width <= start:
            break
        address = max(address, end)
    return f"{family} {address}"


def catalog(source: Path, resources: Path | None = None) -> dict:
    project = _project()
    resource_root = (resources or source.parent).resolve()
    with project.connect(source) as connection:
        controls, resource_names = [], set()
        for row in connection.execute("SELECT * FROM Screen WHERE Id>=0 ORDER BY Id"):
            props = _properties(row["Data"])
            resource_names.update(value for key, value in props.items()
                                  if key in RESOURCE_PROPERTIES and value)
            controls.append({"template_id": row["Id"], "page_id": row["ScreenId"],
                "name": row["Name"], "class": row["ClassName"], "properties": props,
                "writable_properties": sorted(set(props) & project.PROPERTY_TYPES.keys())})
        return {"schema": "inotouchpad.catalog/v1", "database": str(source.resolve()),
            "page_templates": [dict(row) for row in connection.execute(
                "SELECT Id AS id,Name AS name FROM ScreenList WHERE Id BETWEEN 1 AND 39999 ORDER BY Id")],
            "controls": controls,
            "resources": [{"name": name, "path": str(_resource_path(resource_root, name)),
                           "available": _resource_path(resource_root, name).is_file()}
                          for name in sorted(resource_names)],
            "system_functions": project.SYSTEM_FUNCTIONS,
            "property_coverage": "identified Qt properties; binary payloads retained unchanged"}


def export_component(source: Path, ids: list[int], resources: Path, output: Path) -> dict:
    """Export selected controls and native Group descendants without a DB copy."""
    project = _project()
    if output.exists():
        raise ValueError("Component output must be a new path")
    with project.connect(source) as connection:
        selected, pending = {}, list(ids)
        while pending:
            object_id = int(pending.pop())
            if object_id in selected:
                continue
            row = connection.execute("SELECT * FROM Screen WHERE Id=? AND Id>=0", (object_id,)).fetchone()
            if row is None:
                raise ValueError(f"Unknown component control {object_id}")
            selected[object_id] = dict(row)
            child_ids = _properties(row["Data"]).get("childIds", "")
            pending.extend(int(value) for value in child_ids.split(",") if value)
        if not selected:
            raise ValueError("Select at least one control")
        tag_ids, images, events, scripts = set(), set(), [], set()
        for row in selected.values():
            props = _properties(row["Data"])
            for key, value in props.items():
                if key.lower().endswith("tagid") and type(value) is int and value >= 0:
                    tag_ids.add(value)
                if key in RESOURCE_PROPERTIES and value:
                    images.add(value)
                if key in ("graphListId", "textListId", "recipeId", "trendId") and value not in (-1, 0, None):
                    raise ValueError(f"Component {row['Name']} uses {key}; import that definition explicitly")
            for event in connection.execute('SELECT * FROM "function" WHERE TableId=? AND Sender=? ORDER BY Id',
                                            (row["ScreenId"], row["Id"])):
                events.append(dict(event))
                tag_ids.update(int(match[1]) for match in REFERENCE.findall(event["Args"] or "") if match[2] == "1")
                if connection.execute("SELECT 1 FROM ScriptList WHERE Name=?", (event["Slot"],)).fetchone():
                    scripts.add(event["Slot"])
        tags = []
        for tag_id in sorted(tag_ids):
            row = connection.execute("SELECT * FROM Tags WHERE Id=?", (tag_id,)).fetchone()
            if row is None:
                raise ValueError(f"Unresolved component tag {tag_id}")
            tags.append(dict(row))
        translations = [dict(row) for row in connection.execute("SELECT * FROM i18n WHERE RefId IS NOT NULL")
                        if str(row["RefId"]) in {str(key) for key in selected}
                        and row["ClassName"] in {"ScreenScene", *(r["ClassName"] for r in selected.values())}]
        component = {"schema": "inotouchpad.component/v1", "controls": list(selected.values()),
            "tags": tags, "events": events, "translations": translations,
            "required_scripts": sorted(scripts),
            "resources": [{"name": name, "data": _resource_path(resources, name).read_bytes()}
                          for name in sorted(images)]}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(_encode(component), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"component": str(output.resolve()), "controls": len(selected), "tags": len(tags),
            "resources": len(images), "required_scripts": sorted(scripts)}


def import_component(connection, item: dict, resource_dir: Path) -> dict:
    project = _project()
    component = _decode(json.loads(Path(item["source_file"]).read_text(encoding="utf-8-sig")))
    if component.get("schema") != "inotouchpad.component/v1":
        raise ValueError("Unsupported component schema")
    page_id = int(item["page_id"])
    if not connection.execute("SELECT 1 FROM ScreenList WHERE Id=?", (page_id,)).fetchone():
        raise ValueError(f"Unknown component destination page {page_id}")
    prefix = item.get("prefix", "")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", prefix):
        raise ValueError("Component prefix must be a nonempty identifier")
    controls = sorted(component["controls"], key=lambda row: row["Id"])
    first_id = int(item.get("id_base", connection.execute("SELECT coalesce(max(Id),0)+1 FROM Screen").fetchone()[0]))
    ids = {row["Id"]: first_id + index for index, row in enumerate(controls)}
    tag_map = {int(key): int(value) for key, value in item.get("tag_map", {}).items()}
    tag_names = {}
    next_tag_id = int(item.get("tag_id_base", connection.execute("SELECT coalesce(max(Id),0)+1 FROM Tags").fetchone()[0]))
    for row in component["tags"]:
        old_id = row["Id"]
        if old_id not in tag_map:
            if row["ConnectionId"] != 0 or row.get("DataLogId", -1) >= 0 or row.get("ArrayCount", 1) != 1:
                raise ValueError(f"Component tag {row['Name']} requires an explicit tag_map binding")
            tag_map[old_id] = next_tag_id
            next_tag_id += 1
            clone = dict(row)
            clone.update(Id=tag_map[old_id], Name=prefix + "_" + row["Name"], GroupId=2,
                         Address=_local_address(connection, row), SortId=float(tag_map[old_id]))
            project.insert(connection, "Tags", clone)
        target = connection.execute("SELECT Name,DataType,Length FROM Tags WHERE Id=?", (tag_map[old_id],)).fetchone()
        if target is None or target["DataType"] != row["DataType"] or target["Length"] != row["Length"]:
            raise ValueError(f"Incompatible component tag mapping {old_id}")
        tag_names[old_id] = target["Name"]
    page_map = {row["ScreenId"]: page_id for row in controls}
    page_map.update({int(key): int(value) for key, value in item.get("page_map", {}).items()})
    image_names, resource_writes = {}, []
    for image in component["resources"]:
        old_name = image["name"]
        new_name = prefix + "__" + old_name
        destination = _resource_path(resource_dir, new_name)
        if destination.exists() and destination.read_bytes() != image["data"]:
            raise ValueError(f"Conflicting component resource {destination}")
        image_names[old_name] = new_name
        resource_writes.append((destination, image["data"]))
    dx, dy = map(float, item.get("offset", [0, 0]))
    for original in controls:
        row, props = dict(original), _properties(original["Data"])
        updates = {key: tag_map[value] for key, value in props.items()
                   if key.lower().endswith("tagid") and type(value) is int and value >= 0}
        updates.update({key: image_names[value] for key, value in props.items()
                        if key in RESOURCE_PROPERTIES and value in image_names})
        if "childIds" in props:
            updates["childIds"] = "".join(f"{ids[int(value)]}," for value in props["childIds"].split(",") if value)
        if "pos" in props:
            updates["pos"] = [props["pos"][0] + dx, props["pos"][1] + dy]
        if "sceneBoundingRect" in props:
            x, y, width, height = props["sceneBoundingRect"]
            updates["sceneBoundingRect"] = [x + dx, y + dy, width, height]
        if row["ClassName"] in ("AlarmView", "TrendView", "RecipeView") and "geometry" in props:
            x, y, width, height = props["geometry"]
            updates["geometry"] = [x + dx, y + dy, width, height]
        name = prefix + "_" + row["Name"]
        if connection.execute("SELECT 1 FROM Screen WHERE Name=?", (name,)).fetchone():
            raise ValueError(f"Duplicate component control name {name}")
        updates["controlName"] = name
        override = item.get("overrides", {}).get(str(row["Id"]), item.get("overrides", {}).get(row["Name"], {}))
        updates.update(override.get("properties", {}))
        if "text" in override:
            updates["text"] = override["text"]
        row.update(Id=ids[row["Id"]], ScreenId=page_id, Name=name,
                   Data=project.patch_properties(row["Data"], updates))
        project.insert(connection, "Screen", row)
    for original in component["translations"]:
        row = dict(original)
        old_id = int(row["RefId"])
        row.update(Id=connection.execute("SELECT coalesce(max(Id),0)+1 FROM i18n").fetchone()[0], RefId=str(ids[old_id]))
        project.insert(connection, "i18n", row)
    for original in controls:
        override = item.get("overrides", {}).get(str(original["Id"]), item.get("overrides", {}).get(original["Name"], {}))
        if "text" in override:
            project.localize(connection, "ScreenScene", ids[original["Id"]], "text", override["text"])
    script_map = item.get("script_map", {})
    for name in component["required_scripts"]:
        if name not in script_map or not connection.execute("SELECT 1 FROM ScriptList WHERE Name=?", (script_map[name],)).fetchone():
            raise ValueError(f"Component script {name} requires an explicit script_map binding")
    def remap(match):
        _name, old_id, kind = match.groups()
        old_id = int(old_id)
        if kind == "1":
            return f"{tag_names[old_id]}#{tag_map[old_id]}%1"
        if kind == "2":
            if old_id not in page_map:
                raise ValueError(f"Component event page {old_id} requires page_map")
            target = connection.execute("SELECT Name FROM ScreenList WHERE Id=?", (page_map[old_id],)).fetchone()
            if not target:
                raise ValueError(f"Unknown mapped page {page_map[old_id]}")
            return f"{target[0]}#{page_map[old_id]}%2"
        raise ValueError(f"Unsupported component event reference kind %{kind}")
    for original in component["events"]:
        row = dict(original)
        row.update(Id=connection.execute('SELECT coalesce(max(Id),0)+1 FROM "function"').fetchone()[0],
                   TableId=page_id, Sender=ids[row["Sender"]], Slot=script_map.get(row["Slot"], row["Slot"]))
        if row["Args"]:
            row["Args"] = REFERENCE.sub(remap, row["Args"])
        project.insert(connection, "function", row)
    return {"prefix": prefix, "control_ids": ids, "tag_ids": tag_map,
            "resource_writes": resource_writes}
