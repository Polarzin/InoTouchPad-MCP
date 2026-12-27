"""Read-only inventory of InoTouchPad projects and their generated runtime files.

Only Python's standard library is required. Runtime records are explicitly kept
separate from the editable project database, when present.
"""
from __future__ import annotations

import argparse
import configparser
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sqlite3
import struct
import xml.etree.ElementTree as ET
import zlib


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class BinaryReader:
    def __init__(self, data: bytes, offset: int = 0):
        self.data, self.offset = data, offset

    def take(self, count: int) -> bytes:
        if count < 0 or self.offset + count > len(self.data):
            raise ValueError(f"Truncated record at byte {self.offset}: need {count}")
        result = self.data[self.offset:self.offset + count]
        self.offset += count
        return result

    def unpack(self, fmt: str):
        values = struct.unpack(fmt, self.take(struct.calcsize(fmt)))
        return values[0] if len(values) == 1 else list(values)

    def byte_array(self) -> bytes | None:
        count = self.unpack(">I")
        return None if count == 0xFFFFFFFF else self.take(count)

    def qstring(self) -> str | None:
        value = self.byte_array()
        if value is not None and len(value) % 2:
            raise ValueError("Odd QString byte length")
        return None if value is None else value.decode("utf-16-be")


def read_rcc(data: bytes) -> dict[str, bytes]:
    """Decode the Qt RCC v1 container used by runtime.bin (not hmiproj)."""
    if len(data) < 20 or data[:4] != b"qres":
        raise ValueError("Not a Qt RCC resource container")
    version, tree, payload, names = struct.unpack_from(">4I", data, 4)
    if version != 1:
        raise ValueError(f"Unsupported RCC version {version}; expected 1")
    if not all(20 <= pos <= len(data) for pos in (tree, payload, names)):
        raise ValueError("Invalid RCC section offsets")
    resources: dict[str, bytes] = {}
    visited: set[int] = set()

    def visit(index: int, parent: PurePosixPath):
        if index in visited:
            raise ValueError("RCC node referenced more than once")
        visited.add(index)
        node = BinaryReader(data, tree + 14 * index)
        name_offset, flags = node.unpack(">IH")
        if flags & ~3:
            raise ValueError(f"Unsupported RCC node flags {flags}")
        if index == 0:
            path = parent  # Root's name offset is not a usable resource name.
        else:
            name_reader = BinaryReader(data, names + name_offset)
            length = name_reader.unpack(">H")
            name_reader.take(4)  # Qt name hash
            name = name_reader.take(length * 2).decode("utf-16-be")
            if not name or name in (".", "..") or "/" in name or "\\" in name:
                raise ValueError(f"Invalid RCC component {name!r}")
            path = parent / name
        if flags & 2:
            count, start = node.unpack(">II")
            if count > len(data) // 14:
                raise ValueError("RCC directory count exceeds container")
            for child in range(start, start + count):
                visit(child, path)
        else:
            _country, _language, offset = node.unpack(">HHI")
            resource = BinaryReader(data, payload + offset).byte_array()
            if resource is None:
                raise ValueError("Null RCC payload")
            if flags & 1:
                expected = struct.unpack(">I", resource[:4])[0]
                resource = zlib.decompress(resource[4:])
                if len(resource) != expected:
                    raise ValueError("RCC qCompress size mismatch")
            resources[str(path)] = resource

    visit(0, PurePosixPath())
    return resources


def blob_summary(value: bytes) -> dict:
    return {"encoding": "binary", "bytes": len(value), "sha256": digest(value)}


def read_tags(data: bytes) -> dict:
    """Read runtime Tags.dat v3/v4 records; preserve undecoded fields as bytes.

    This format is mixed endian: the fixed tag struct is little endian, while
    QByteArray lengths and the file header use QDataStream's big endian order.
    The names/address/initial value fields are UTF-8 byte arrays, not QStrings.
    """
    stream = BinaryReader(data)
    reserved, version, count = stream.unpack(">III")
    if reserved != 0 or version not in (3, 4) or count > len(data) // 45:
        raise ValueError("Unsupported Tags.dat header")
    rows = []
    for _ in range(count):
        start = stream.offset
        fixed = stream.take(45)
        strings = [stream.byte_array() for _ in range(4)]
        if version == 3:
            # Qt4 QVariant::Hash is type 28, not a QByteArray length.
            # https://github.com/qt/qt/blob/4.8/src/corelib/kernel/qvariant.h
            option_start = stream.offset
            option_type, option_null = stream.unpack(">IB")
            if option_type != 28 or option_null not in (0, 1):
                raise ValueError("Unsupported v3 tag options QVariant")
            option_count = stream.unpack(">I")
            if option_count > len(data) // 9:
                raise ValueError("Invalid v3 tag options count")
            for _ in range(option_count):
                stream.qstring()
                _, stream.offset = read_variant(data, stream.offset)
            options = data[option_start:stream.offset]
        else:
            options_length = stream.unpack(">I")
            options = None if options_length == 0xFFFFFFFF else stream.take(options_length)
        has_extra = stream.unpack(">B")
        if has_extra not in (0, 1):
            raise ValueError(f"Invalid tag extra flag at byte {stream.offset - 1}")
        extra = stream.take(4) if has_extra else b""
        decoded = [None if value is None else value.decode("utf-8") for value in strings]
        rows.append({
            "id": struct.unpack_from("<I", fixed)[0],
            "name": decoded[0], "address": decoded[1],
            "initial_value": decoded[2], "comment": decoded[3],
            "connection_id": struct.unpack_from("<I", fixed, 12)[0],
            "offset": start, "bytes": stream.offset - start,
            "fixed_fields_hex": fixed.hex(),
            "options": blob_summary(options or b""),
            "extra_hex": extra.hex(),
        })
    if len({row["id"] for row in rows}) != count:
        raise ValueError("Duplicate runtime tag IDs")
    return {"format_version": version, "declared_count": count,
            "parsed_count": len(rows), "parsed_bytes": stream.offset,
            "trailing_hex": data[stream.offset:].hex(), "tags": rows}


FONT_FIELDS = ">di5BHBii"
QTRANSFORM_IDENTITY = (1., 0., 0., 0., 1., 0., 0., 0., 1.)


def read_qfont(stream: BinaryReader) -> dict:
    family = stream.qstring()
    fields = stream.unpack(FONT_FIELDS)
    return {"family": family, "point_size": fields[0], "pixel_size": fields[1], "weight": fields[5]}


def read_qcolor(stream: BinaryReader):
    spec, alpha, red, green, blue, pad = stream.unpack(">B5H")
    if spec == 1:
        channels = (red, green, blue) if alpha == 65535 else (alpha, red, green, blue)
        return "#" + "".join(f"{component >> 8:02x}" for component in channels)
    return {"spec": spec, "components": [alpha, red, green, blue, pad]}


def read_plain_qbrush(stream: BinaryReader) -> dict:
    style = stream.unpack(">B")
    if style > 14:
        raise ValueError("Gradient and texture brushes are outside the writable brush format")
    color = read_qcolor(stream)
    # The confirmed SPC6 stream includes an identity QTransform. Legacy
    # streams without it can put the next property at this exact offset.
    if tuple(stream.unpack(">9d")) != QTRANSFORM_IDENTITY:
        raise ValueError("Unsupported Qt4 QBrush transform layout")
    return {"style": style, "color": color}


def read_variant(data: bytes, offset: int) -> tuple[object, int]:
    stream = BinaryReader(data, offset)
    type_id, null = stream.unpack(">IB")
    if null not in (0, 1):
        raise ValueError("Invalid QVariant null flag")
    primitives = {1: ">B", 2: ">i", 3: ">I", 4: ">q", 5: ">Q", 6: ">d",
                  19: ">4i", 20: ">4d", 21: ">2i", 22: ">2d", 25: ">2i", 26: ">2d"}
    if type_id in primitives:
        value = stream.unpack(primitives[type_id])
        if type_id == 1:
            if value not in (0, 1):
                raise ValueError("Invalid QVariant bool")
            value = bool(value)
    elif type_id == 10:
        value = stream.qstring()
    elif type_id == 11:
        count = stream.unpack(">I")
        if count > 10000:
            raise ValueError("QStringList count exceeds supported range")
        value = [stream.qstring() for _ in range(count)]
    elif type_id == 12:
        raw = stream.byte_array()
        value = None if raw is None else blob_summary(raw)
    elif type_id == 64:
        value = read_qfont(stream)
    elif type_id == 66:
        value = read_plain_qbrush(stream)
    elif type_id == 67:
        value = read_qcolor(stream)
    else:
        raise ValueError(f"QVariant type {type_id} not decoded")
    return value, stream.offset


def property_candidates(data: bytes) -> list[dict]:
    """Locate QString-key/QVariant properties, retaining offsets for audit.

    This is a partial projection, not a complete QDataStream deserializer.
    Unhandled GUI types and nested vendor byte arrays are not silently invented.
    """
    results = []
    outer_end = string_end = 0
    for offset in range(max(0, len(data) - 9)):
        if offset < string_end:
            continue
        length = int.from_bytes(data[offset:offset + 4], "big")
        if not 2 <= length <= 128 or length % 2 or offset + length + 9 > len(data):
            continue
        try:
            key = data[offset + 4:offset + 4 + length].decode("utf-16-be")
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*", key):
                continue
            value_offset = offset + 4 + length
            value, end = read_variant(data, value_offset)
        except (ValueError, UnicodeError, struct.error):
            continue
        type_id = int.from_bytes(data[value_offset:value_offset + 4], "big")
        results.append({"offset": offset, "end": end, "key": key, "variant_type": type_id, "value": value})
        if offset >= outer_end:
            outer_end = end
            if type_id == 10:
                # Only an outer QString owns its bytes. Nested candidates
                # remain visible for the writer's overlap check.
                string_end = end
    return results


def read_page(name: str, data: bytes, tags: dict[int, dict]) -> dict:
    candidates = property_candidates(data)
    starts = [item for item in candidates if item["key"] == "classId"]
    objects = []
    for index, item in enumerate(starts):
        end = starts[index + 1]["offset"] if index + 1 < len(starts) else len(data)
        properties = [entry for entry in candidates if item["offset"] <= entry["offset"] < end]
        values = {entry["key"]: entry["value"] for entry in properties}
        bindings = []
        for entry in properties:
            if entry["key"].lower().endswith("tagid") and isinstance(entry["value"], int):
                tag = tags.get(entry["value"])
                bindings.append({"property": entry["key"], "tag_id": entry["value"],
                                 "tag_name": tag["name"] if tag else None,
                                 "resolved": tag is not None})
        objects.append({"class_id": item["value"], "id": values.get("id"),
                        "name": values.get("objectName"), "offset": item["offset"],
                        "properties": properties, "bindings": bindings})
    page_id = int(PurePosixPath(name).stem)
    return {"id": page_id, "resource": name, "bytes": len(data), "sha256": digest(data),
            "name": objects[0]["name"] if objects else None,
            "object_count": len(objects), "objects": objects,
            "coverage": "partial_property_projection; GUI variants and nested vendor fields remain binary"}


_SECRET = re.compile(r"password|passwd|secret|credential|token", re.I)


def sqlite_inventory(path: Path) -> dict:
    result = {"path": path.name, "sha256": digest(path.read_bytes()), "tables": []}
    try:
        with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as connection:
            connection.execute("PRAGMA query_only=ON")
            for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
                quoted = '"' + name.replace('"', '""') + '"'
                raw_columns = connection.execute(f"PRAGMA table_info({quoted})").fetchall()
                columns = [{"name": row[1], "type": row[2], "not_null": bool(row[3]),
                            "default": "[redacted]" if _SECRET.search(row[1]) else row[4],
                            "primary_key": row[5]} for row in raw_columns]
                rows = []
                for row in connection.execute(f"SELECT * FROM {quoted}"):
                    rows.append({column["name"]: ("[redacted]" if _SECRET.search(column["name"])
                                 else blob_summary(value) if isinstance(value, bytes) else value)
                                 for column, value in zip(columns, row)})
                result["tables"].append({"name": name, "columns": columns,
                                         "row_count": len(rows), "rows": rows})
            result["integrity_check"] = connection.execute("PRAGMA quick_check").fetchone()[0]
    except sqlite3.DatabaseError as error:
        result["error"] = str(error)
    return result


def read_symbols(path: Path) -> dict:
    root = ET.parse(path).getroot()
    local = lambda node: node.tag.rsplit("}", 1)[-1]
    symbols = []

    def walk(node, parent=""):
        name = node.get("name")
        full = f"{parent}.{name}" if parent else name or ""
        if node.get("type"):
            symbols.append({"name": full, "type": node.get("type"), "access": node.get("access")})
        for child in node:
            if local(child) == "Node":
                walk(child, full)

    for node in root:
        if local(node) == "NodeList":
            for child in node:
                walk(child)
    return {"path": str(path), "sha256": digest(path.read_bytes()),
            "project": next((dict(node.attrib) for node in root.iter() if local(node) == "ProjectInfo"), {}),
            "symbol_count": len(symbols), "symbols": symbols,
            "scope": "historical project DevXml; not a live PLC or current-project compatibility check"}



def inspect_project(source: Path, output: Path) -> dict:
    source, output = source.resolve(), output.resolve()
    if output == source or source in output.parents:
        raise ValueError("Output must be outside the inspected source directory")
    if not source.is_dir():
        raise ValueError(f"Source directory does not exist: {source}")
    output.mkdir(parents=True, exist_ok=True)
    files = [{"path": path.relative_to(source).as_posix(), "bytes": path.stat().st_size,
              "sha256": digest(path.read_bytes())} for path in sorted(source.rglob("*")) if path.is_file()]
    report = {"schema": "inotouchpad.inventory/v1", "source": str(source), "files": files,
              "editable_project": [], "runtime": {}, "databases": [], "symbols": []}
    for path in sorted(source.glob("*.hmiproj")):
        data = path.read_bytes()
        clear = data.startswith(b"SQLite format 3\0")
        entry = {"path": path.name, "bytes": len(data), "sha256": digest(data),
                 "header_hex": data[:32].hex(), "plain_sqlite": clear,
                 "editable_project_read": clear,
                 "format_evidence": "plain SQLite" if clear else
                    "Opaque native project. Only metadata is reported."}
        if clear:
            entry["database"] = sqlite_inventory(path)
            entry["editable_project_read"] = "error" not in entry["database"]
        report["editable_project"].append(entry)
    resources = read_rcc((source / "runtime.bin").read_bytes()) if (source / "runtime.bin").exists() else {}
    resource_dir = output / "resources"
    for name, data in resources.items():
        destination = resource_dir.joinpath(*PurePosixPath(name).parts)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
    runtime = report["runtime"]
    runtime["resources"] = [{"path": name, "bytes": len(data), "sha256": digest(data)} for name, data in resources.items()]
    runtime["tags"] = read_tags(resources["Tags.dat"]) if "Tags.dat" in resources else {"tags": []}
    tag_map = {tag["id"]: tag for tag in runtime["tags"]["tags"]}
    runtime["pages"] = [read_page(name, data, tag_map) for name, data in resources.items()
                        if re.fullmatch(r"\d+\.sr", name) and name != "0.sr"]
    if "0.sr" in resources:
        global_keys = {"Version", "NewVersion", "DeviceType", "IsRotate", "ScreenSize", "StartLanguage", "StartStyle"}
        runtime["global_properties"] = [entry for entry in property_candidates(resources["0.sr"])
                                        if entry["key"] in global_keys]
    if (source / "runtime.ini").exists():
        config = configparser.ConfigParser(interpolation=None)
        config.read(source / "runtime.ini", encoding="utf-8-sig")
        runtime["configured_screen_ids"] = [int(value.strip()) for value in config.get("General", "ScreenList", fallback="").split(",") if value.strip()]
    for name in ("runtime.db", "alarmtable.db"):
        if (source / name).exists():
            report["databases"].append(sqlite_inventory(source / name))
    for path in sorted((source / "DevXml").glob("*.xml")):
        report["symbols"].append(read_symbols(path))
    report["summary"] = {"file_count": len(files), "runtime_resource_count": len(resources),
        "runtime_page_count": len(runtime["pages"]), "runtime_tag_count": len(tag_map),
        "runtime_object_count": sum(page["object_count"] for page in runtime["pages"]),
        "editable_project_read": bool(report["editable_project"]) and all(project["editable_project_read"] for project in report["editable_project"]),
        "boundary": "Generated runtime data and historical DevXml are not the complete editable project or current PLC compatibility proof"}
    (output / "inventory.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = inspect_project(args.source, args.output)
    except (ValueError, OSError, ET.ParseError, struct.error, zlib.error) as error:
        parser.exit(2, f"reader: {error}\n")
    print(json.dumps({"inventory": str((args.output / "inventory.json").resolve()), **report["summary"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
