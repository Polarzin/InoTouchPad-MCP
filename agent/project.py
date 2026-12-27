"""Inspect and patch an editable InoTouchPad SQLite database.

Copy object templates and patch known Qt properties, preserving unknown bytes.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import sqlite3
import struct
import tempfile
from urllib.parse import urlsplit

from reader import (BinaryReader, FONT_FIELDS, QTRANSFORM_IDENTITY, digest,
                    property_candidates, read_plain_qbrush, read_qfont)


TEMPLATES = {"text": 798, "button": 491, "indicator": 531,
             "number": 807, "alarm": 0}
PROPERTY_TYPES = {"text": 10, "controlName": 10, "styleSheet": 10,
    "geometry": 20, "sceneBoundingRect": 20, "rect": 20, "pos": 26, "zValue": 6,
    "autoResize": 1, "operationRecordEnabled": 1, "isTemplate": 1,
    "tagId": 2, "editMode": 2, "decimals": 2, "maxLength": 2,
    "writeTagMode": 2, "activeScreenId": 2, "autoRepeat": 1,
    "alarmClasses": 11, "alarmMode": 2, "ackAlarm": 1,
    "StartScreen": 2, "templateIds": 11,
    "font": 64, "i18nFonts": 12, "backgroundBrush": 66, "backgroundColor": 67, "fillStyle": 2,
    "viEnabled": 1, "viStatus": 1, "viTagId": 2, "viBottom": 2, "viTop": 2,
    "widEnabled": 1, "widStatus": 1, "widTagId": 2,
    "iconName": 10, "pixmapName": 10, "childIds": 10,
    "alarmLogId": 2, "isDisplayLeaveAlarm": 1,
    "trendId": 25, "trendInfomation": 10, "xMode": 2, "showTable": 1,
    # RecipeView int Q_PROPERTY fields read from the native SPC6 control.
    "recipeId": 2, "recipeTagId": 2, "dataRecordTagId": 2, "dataRecordTagForNameId": 2}
TAG_TYPES = {"bool": (9, 1), "int16": (3, 2), "uint16": (4, 2), "int32": (5, 4), "uint32": (6, 4),
             "float32": (7, 4), "float64": (8, 8), "string": (10, 40),
             "int64": (15, 8)}


def qstring(value: str | None) -> bytes:
    if value is None:
        return b"\xff" * 4
    data = value.encode("utf-16-be")
    return struct.pack(">I", len(data)) + data


def qcolor(value: str) -> bytes:
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        raise ValueError("Native solid color requires #RRGGBB")
    channels = [int(value[i:i + 2], 16) * 257 for i in (1, 3, 5)]
    return struct.pack(">B5H", 1, 65535, *channels, 0)


def update_font(raw: bytes, pixel_size: int | None, bold: bool | None) -> bytes:
    stream = BinaryReader(raw)
    stream.qstring()
    size_offset = stream.offset
    fields = stream.unpack(FONT_FIELDS)
    if pixel_size is not None:
        fields[:2] = [-1.0, pixel_size]
    if bold is not None:
        fields[5] = 75 if bold else 50  # Qt4 QFont::Bold / QFont::Normal.
    return raw[:size_offset] + struct.pack(FONT_FIELDS, *fields)


def font_properties(data: bytes, properties: list[dict], requested: dict) -> dict:
    if not isinstance(requested, dict) or not requested or requested.keys() - {"pixel_size", "bold"}:
        raise ValueError("font requires pixel_size and/or bold")
    pixel_size, bold = requested.get("pixel_size"), requested.get("bold")
    if "pixel_size" in requested and (type(pixel_size) is not int or not 0 < pixel_size < 2**31):
        raise ValueError("font.pixel_size must be a positive integer")
    if "bold" in requested and type(bold) is not bool:
        raise ValueError("font.bold must be a boolean")
    original = {item["key"]: data[item["offset"] + len(qstring(item["key"])) + 5:item["end"]]
                for item in properties if (item["key"], item["variant_type"]) in (("font", 64), ("i18nFonts", 12))}
    # The active SPC6 default for plain controls without an i18n font record.
    default_font = qstring("Droid Sans Fallback") + struct.pack(FONT_FIELDS, -1.0, 20, 5, 1, 0, 50, 16, 100, 1, 0, 0)
    fallback = original.get("font", default_font)
    fonts = {f"i18n_{language}": fallback for language in (3, 2, 1)}
    if "i18nFonts" in original:
        raw = BinaryReader(original["i18nFonts"]).byte_array()
        if raw:
            stream = BinaryReader(raw)
            for _ in range(stream.unpack(">I")):
                language = stream.qstring()
                start = stream.offset
                read_qfont(stream)
                fonts[language] = raw[start:stream.offset]
            if stream.offset != len(raw):
                raise ValueError("Unsupported trailing data in i18nFonts")
    localized = struct.pack(">I", len(fonts)) + b"".join(
        qstring(language) + update_font(raw, pixel_size, bold) for language, raw in fonts.items())
    updates = {"i18nFonts": localized}
    if "font" in original:
        updates["font"] = update_font(original["font"], pixel_size, bold)
    return updates


def variant(type_id: int, value) -> bytes:
    fixed = {1: ">B", 2: ">i", 3: ">I", 4: ">q", 5: ">Q", 6: ">d",
             19: ">4i", 20: ">4d", 21: ">2i", 22: ">2d", 25: ">2i", 26: ">2d"}
    if type_id in fixed:
        values = value if isinstance(value, (list, tuple)) else [value]
        if type_id in (19, 21, 25):
            if any(not isinstance(item, (int, float)) or not math.isfinite(item) or int(item) != item for item in values):
                raise ValueError("Native integer geometry requires integral coordinates")
            values = list(map(int, values))
        data = struct.pack(fixed[type_id], *values)
    elif type_id == 10:
        data = qstring(value)
    elif type_id == 11:
        data = struct.pack(">I", len(value)) + b"".join(qstring(str(item)) for item in value)
    elif type_id in (12, 64) and isinstance(value, bytes):
        data = struct.pack(">I", len(value)) + value if type_id == 12 else value
    elif type_id == 66:
        data = b"\x01" + qcolor(value) + struct.pack(">9d", *QTRANSFORM_IDENTITY)
    elif type_id == 67:
        data = qcolor(value)
    else:
        raise ValueError(f"Writing QVariant {type_id} is unsupported")
    return struct.pack(">IB", type_id, 0) + data


def patch_properties(data: bytes, updates: dict) -> bytes:
    """Replace identified spans and insert properties in their native section."""
    properties = property_candidates(data)
    opaque = [item for item in properties if item["variant_type"] == 12]
    properties = [item for item in properties if not any(
        outer["offset"] < item["offset"] < outer["end"] for outer in opaque)]
    updates = dict(updates)
    if "i18nFonts" in updates:
        raise ValueError("Use font to set native localized fonts")
    if "font" in updates:
        requested = updates.pop("font")
        updates.update(font_properties(data, properties, requested))
    patches, additions, animation_additions = [], [], []
    no_pen = updates.pop("no_pen", False)
    if type(no_pen) is not bool:
        raise ValueError("no_pen must be a boolean")
    if no_pen:
        marker = qstring("pen") + struct.pack(">IB", 77, 0)
        pen_offsets = [match.end() for match in re.finditer(re.escape(marker), data)
                       if not any(item["offset"] < match.start() < item["end"] for item in opaque)]
        if len(pen_offsets) != 1:
            raise ValueError("no_pen requires one native Qt4 QPen property in the template")
        offset = pen_offsets[0]
        pen = BinaryReader(data, offset)
        try:
            flags, cosmetic = pen.unpack(">HB")
            if flags & ~0x01FF or cosmetic not in (0, 1) or (flags & 0x0F) > 6:
                raise ValueError("Invalid QPen flags or cosmetic marker")
            pen.take(8)  # Width.
            read_plain_qbrush(pen)
            pen.take(8)  # Miter limit.
            dash_count = pen.unpack(">I")
            pen.take(8 * (dash_count + 1))  # Dash pattern and offset.
        except ValueError as error:
            raise ValueError("Unsupported Qt4 QPen layout") from error
        # Qt::NoPen clears only MPenStyle, preserving cap/join and the rest of the pen.
        patches.append((offset, offset + 2, struct.pack(">H", flags & ~0x0F)))
    for key, value in updates.items():
        if key not in PROPERTY_TYPES:
            raise ValueError(f"Unsupported writable property {key}")
        matches = [item for item in properties if item["key"] == key]
        if len(matches) > 1:
            raise ValueError(f"Ambiguous property {key}: {len(matches)} matches")
        if matches:
            item = matches[0]
            # Preserve the existing QVariant type even when a template differs.
            encoded = qstring(key) + variant(item["variant_type"], value)
            patches.append((item["offset"], item["end"], encoded))
        else:
            if key in ("backgroundBrush", "backgroundColor") and qstring(key) in data:
                raise ValueError(f"Unsupported existing {key} format")
            group = animation_additions if key.startswith(("vi", "wid")) else additions
            group.append(qstring(key) + variant(PROPERTY_TYPES[key], value))
    animation = next((item for item in properties if item["key"] == "section"
                      and item["value"] in ("WidgetItemAnimation", "ShapeItemAnimation")), None)
    insertions = {}
    if additions:
        before_widget_animation = animation and animation["value"] == "WidgetItemAnimation"
        insertions[animation["offset"] if before_widget_animation else len(data)] = b"".join(additions)
    if animation_additions:
        end = next((item["offset"] for item in properties if animation and item["key"] == "section"
                    and item["offset"] > animation["offset"]), len(data))
        header = b"" if animation else qstring("section") + variant(10, "WidgetItemAnimation")
        insertions[end] = insertions.get(end, b"") + header + b"".join(animation_additions)
    patches.extend((offset, offset, encoded) for offset, encoded in insertions.items())
    for start, end, encoded in sorted(patches, reverse=True):
        if any((item["offset"], item["end"]) != (start, end)
               and item["offset"] < end and start < item["end"] for item in properties):
            raise ValueError(f"Overlapping native property spans at byte {start}")
        data = data[:start] + encoded + data[end:]
    return data


def connect(path: Path, readonly=True):
    connection = sqlite3.connect(path.resolve().as_uri() + ("?mode=ro" if readonly else "?mode=rw"), uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def properties(data) -> dict:
    return {item["key"]: item["value"] for item in property_candidates(data or b"")}


def summary(path: Path) -> dict:
    with connect(path) as connection:
        pages = [dict(row) for row in connection.execute("SELECT Id,Name,FolderId FROM ScreenList ORDER BY Id")]
        for page in pages:
            page["kind"] = ("metadata" if page["Id"] in (-2, -1) else "template" if page["Id"] < -2
                            else "system" if page["Id"] in (40000, 40001) else "user")
            page["events"] = [dict(row) for row in connection.execute(
                'SELECT * FROM "function" WHERE TableId=? AND Sender=-1 ORDER BY Id', (page["Id"],))]
        objects = []
        for row in connection.execute("SELECT * FROM Screen WHERE Id>=0 ORDER BY Id"):
            objects.append({"id": row["Id"], "page_id": row["ScreenId"], "name": row["Name"],
                            "class": row["ClassName"], "properties": properties(row["Data"]),
                            "data_sha256": digest(row["Data"] or b""),
                            "events": [dict(event) for event in connection.execute(
                                'SELECT * FROM "function" WHERE TableId=? AND Sender=? ORDER BY Id',
                                (row["ScreenId"], row["Id"]))]})
        return {"schema": "inotouchpad.editable/v1", "database": str(path.resolve()),
                "pages": pages, "objects": objects,
                "connections": [{"id": row["Id"], "name": row["Name"], "driver": row["Driver"],
                    "enabled": row["Enabled"], "online": row["Online"], "interface": row["Interface"],
                    "data_sha256": digest(row["Data"] or b"")} for row in connection.execute(
                        "SELECT * FROM Connections WHERE Id>0 ORDER BY Id")],
                "opcua_nodes": [dict(row) for row in connection.execute("SELECT * FROM OPCUAClientTags ORDER BY Id")],
                "scripts": [{"id": row["Id"], "name": row["Name"], "data_sha256": digest(row["Data"] or b"")}
                    for row in connection.execute("SELECT * FROM ScriptList ORDER BY Id")],
                "schedulers": [dict(row) for row in connection.execute("SELECT * FROM Schedulers ORDER BY Id")],
                "tags": [dict(row) for row in connection.execute("SELECT * FROM Tags ORDER BY Id")],
                "alarms": [dict(row) | {"translations": [dict(text) for text in connection.execute(
                    "SELECT i18n_1,i18n_2,i18n_3 FROM i18n WHERE ClassName='DiscreteAlarms' AND RefId=? AND propName='Text'",
                    (str(row["Id"]),))]} for row in connection.execute("SELECT * FROM DiscreteAlarms ORDER BY Id")],
                "quick_check": connection.execute("PRAGMA quick_check").fetchone()[0]}


def insert(connection, table: str, row: dict):
    cols = list(row)
    quote = lambda name: '"' + name.replace('"', '""') + '"'
    connection.execute(f'INSERT INTO {quote(table)} ({",".join(map(quote, cols))}) VALUES ({",".join("?" for _ in cols)})',
                       [row[col] for col in cols])


def localize(connection, class_name: str, ref_id: int, prop: str, text: str):
    connection.execute("DELETE FROM i18n WHERE ClassName=? AND RefId=? AND propName=?", (class_name, str(ref_id), prop))
    next_id = connection.execute("SELECT coalesce(max(Id),0)+1 FROM i18n").fetchone()[0]
    insert(connection, "i18n", {"Id": next_id, "ClassName": class_name, "RefId": str(ref_id), "propName": prop,
                                "i18n_1": text, "i18n_2": text, "i18n_3": text})


def clean_minimal(connection):
    """Retain vendor/system settings, but discard prior business behavior."""
    # Tables whose entries can execute or refer to the old business objects.
    clear = ["function", "Schedulers", "ScriptList", "HotKey", "DataTransmit", "TableTrigger",
             "TagsMapping", "Tags_Array", "StructList", "SharedTagsMapping", "OPCUAClientTags",
             "DiscreteAlarms", "AnalogAlarms", "Elements", "DataRecords", "Trends",
             "IoMonitorInfo", "IOTPublishEntry", "IOTPublishList", "PublishEntry", "PublishList",
             "SubscribeEntry", "SubscribeList", "WriteDBEntry", "WriteDBList", "ReadDBEntry", "ReadDBList",
             "commandDBEntry", "commandDBList", "GroupRecord"]
    existing = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for name in clear:
        if name in existing:
            connection.execute(f'DELETE FROM "{name}"')
    for name in ("DataLogs", "AlarmLogs", "AlarmGrade"):
        if name in existing:
            connection.execute(f'DELETE FROM "{name}" WHERE Id>=0')
    connection.execute("UPDATE AlarmClasses SET LogId=-1")
    connection.execute("DELETE FROM Screen WHERE ScreenId NOT IN (-1,40000,40001)")
    connection.execute("DELETE FROM ScreenList WHERE Id NOT IN (-2,-1,40000,40001)")
    connection.execute("DELETE FROM Tags WHERE Id>=0")
    connection.execute("DELETE FROM RecipeList WHERE Id>=0")
    # Preserve vendor translations and system alarm objects; fresh controls use new rows.
    connection.execute("DELETE FROM i18n WHERE RefId IS NOT NULL AND ClassName NOT IN ('AlarmClasses','Groups','Users','TextList','TextEntry','Font') AND NOT (ClassName='ScreenList' AND RefId IN ('40000','40001')) AND NOT (ClassName='AlarmView' AND RefId IN ('0','1'))")
    connection.execute("UPDATE Connections SET Enabled=0,Online=0 WHERE Id>0")
    return clear


def create_opcua_connection(connection, item: dict):
    """Create the native SPC6 anonymous OPC UA connection used by local simulation.

    The fourteen QVariantMap properties and single-group TagsTree were captured
    from an original editor save, not inferred from the runtime package.
    """
    if item.get("kind") != "opcua":
        raise ValueError("Only the native opcua connection kind is supported")
    endpoint = urlsplit(item["endpoint"])
    if (endpoint.scheme != "opc.tcp" or endpoint.hostname != "127.0.0.1"
            or endpoint.username or endpoint.password or endpoint.path not in ("", "/")
            or endpoint.query or endpoint.fragment or endpoint.port is None):
        raise ValueError("OPC UA simulation endpoint must be opc.tcp://127.0.0.1:PORT")
    connection_id, group_id = int(item["id"]), int(item["group_id"])
    if connection_id <= 0 or group_id <= 0:
        raise ValueError("Connection and group IDs must be positive")
    interval = int(item.get("interval_ms", 100))
    timeout = int(item.get("timeout_ms", 1000))
    if not 10 <= interval <= 9000 or not 10 <= timeout <= 9000:
        raise ValueError("OPC UA interval and timeout must be within 10..9000 ms")
    values = {
        "XmlFilePath": (10, ""), "VerificationType": (2, 0),
        "User Password": (10, ""), "User Name": (10, ""),
        "TimeOut": (2, timeout), "Session Name": (10, "IT7000_OPCUA"),
        "Read Mode": (10, "initiative"), "Port": (2, endpoint.port),
        "Monitor Time": (2, interval), "Interval": (2, interval),
        "Interface": (10, "Ethernet"), "IP_Address": (10, "127.0.0.1"),
        "Data Encryption": (10, "None"), "Connection Encryption": (10, "None")}
    data = struct.pack(">I", len(values)) + b"".join(
        qstring(key) + variant(*value) for key, value in values.items())
    # Native single root tree: one groupId attribute (little-endian Int32).
    tree = bytes.fromhex("0121000000010000000000000000000401010867726f75704964000104") + struct.pack("<i", group_id)
    group = {"Id": group_id, "Name": item["name"] + "_Tags"}
    # Older installed examples use Connections.TagsTree alone. The SPC6
    # editor upgrade additionally introduces TagList.ConnectionId.
    if "ConnectionId" in {row[1] for row in connection.execute("PRAGMA table_info(TagList)")}:
        group["ConnectionId"] = connection_id
    insert(connection, "TagList", group)
    insert(connection, "Connections", {"Id": connection_id, "Name": item["name"],
        "Driver": "OPC UA Client", "Online": 1, "Data": data, "Comment": "Local Control Win simulation",
        "Interface": "Ethernet", "Other": None, "SortId": float(connection_id),
        "TagsTree": tree, "Enabled": 1})


def create_tag(connection, item: dict, base: dict):
    tag = dict(base)
    type_name = item.get("type", "int16")
    if type_name not in TAG_TYPES:
        raise ValueError(f"Unsupported tag type {type_name}")
    type_id, length = TAG_TYPES[type_name]
    connection_id = int(item.get("connection_id", 0))
    driver = connection.execute("SELECT Driver FROM Connections WHERE Id=?", (connection_id,)).fetchone()
    if not driver:
        raise ValueError(f"Unknown connection {connection_id}")
    tag.update({"Id": int(item["id"]), "Name": item["name"],
                "ConnectionId": connection_id, "DataType": type_id,
                "Length": int(item.get("length", length)), "Address": item["address"],
                "StartValue": str(item.get("initial", "0" if connection_id == 0 else "")), "GroupId": int(item.get("group_id", 2)),
                "Driver": item.get("driver", "<Internal tag>" if connection_id == 0 else driver[0]), "SortId": float(item["id"]),
                "UpperLimit": f'{item["maximum"]}#1' if "maximum" in item else "<No limit>#0",
                "LowerLimit": f'{item["minimum"]}#1' if "minimum" in item else "<No limit>#0"})
    if "minimum" in item and "maximum" in item and item["minimum"] > item["maximum"]:
        raise ValueError("Tag minimum must not exceed maximum")
    if "acquisition_cycle_id" in item:
        cycle_id = int(item["acquisition_cycle_id"])
        if not connection.execute("SELECT 1 FROM Cycles WHERE Id=? AND Id>0", (cycle_id,)).fetchone():
            raise ValueError(f"Unknown acquisition cycle {cycle_id}")
        tag["AcquisitionCycleId"] = cycle_id
    if "acquisition_mode" in item:
        mode = int(item["acquisition_mode"])
        if mode not in (0, 1, 2):
            raise ValueError("Acquisition mode must be 0, 1 or 2")
        tag["AcquisitionMode"] = mode
    if driver[0] == "OPC UA Client":
        ua_type = {"bool": "Boolean", "int64": "Int64", "uint32": "UInt32",
                   "int32": "Int32", "float64": "Double", "uint16": "UInt16", "string": "String"}.get(type_name)
        if ua_type is None:
            raise ValueError("Only native-mapped OPC UA bool/int64/uint16/uint32/int32/float64/string bindings are supported")
        if type_name == "string":
            # Installed SPC6 OPCUACommunicationDevice.dll: UA builtin 12 ->
            # Tags.DataType=10, Tags.Length=512 (RVA fe02 / fe74).
            # This native storage length is distinct from PLC STRING(n).
            if "length" in item and int(item["length"]) != 512:
                raise ValueError("Native OPC UA String storage length must be 512")
            tag["Length"] = 512
        if not item.get("opcua_display_name"):
            raise ValueError("OPC UA tag requires its browsed opcua_display_name")
        insert(connection, "OPCUAClientTags", {"ConnectionId": connection_id,
            "DisplayName": item["opcua_display_name"], "NodeID": item["address"], "DataType": ua_type})
    insert(connection, "Tags", tag)
    return tag


# Signatures observed in the installed button and Recipe_func editable examples.
SYSTEM_FUNCTIONS = {
    "SetBit": ("tag",), "ResetBit": ("tag",), "InvertBit": ("tag",),
    "SetValue": ("tag", "number"), "InvertBitInTag": ("tag", "int"),
    "IncreaseValue": ("tag", "number", "number"), "DecreaseValue": ("tag", "number", "number"),
    "ActivateScreen": ("page",), "ActivateScreenByNumber": ("tag",),
    "LoadDataRecord": ("tag", "tag", "tag"),
    "SaveDataRecord": ("tag", "tag", "int", "int", "tag"),
    "GetDataRecordFromPLC": ("tag", "tag", "int", "int", "tag"),
    "SetDataRecordToPLC": ("tag", "tag", "int", "tag"),
    "GetDataRecordTagsFromPLC": ("tag", "tag"), "SetDataRecordTagsToPLC": ("tag", "tag"),
    "DeleteDataRecord": ("tag", "tag", "int", "int", "tag"),
    "SetRecipeTags": ("tag", "int", "int", "tag"),
}


def system_arguments(connection, slot: str, arguments: list[dict]) -> str:
    signature = SYSTEM_FUNCTIONS.get(slot)
    if signature is None or len(signature) != len(arguments):
        raise ValueError(f"Unsupported signature for system function {slot}")
    encoded = []
    for expected, argument in zip(signature, arguments):
        if expected in ("tag", "page"):
            key, table, kind = ("tag_id", "Tags", 1) if expected == "tag" else ("page_id", "ScreenList", 2)
            if set(argument) != {key}:
                raise ValueError(f"{slot} requires {key}")
            target_id = int(argument[key])
            target = connection.execute(f"SELECT Name FROM {table} WHERE Id=?", (target_id,)).fetchone()
            if not target:
                raise ValueError(f"Unknown {expected} {target_id}")
            encoded.append(f"{target[0]}#{target_id}%{kind}")
        else:
            value = argument.get("value")
            if argument.get("type") not in ("int", "float") or type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError(f"{slot} requires a finite numeric argument")
            if (expected == "int" or argument["type"] == "int") and int(value) != value:
                raise ValueError(f"{slot} requires an integral argument")
            encoded.append(str(int(value)) if int(value) == value else repr(value))
    return "(" + ",".join(encoded) + ")"


def add_events(connection, page_id: int, object_id: int, events: list[dict]):
    for event in events:
        allowed = ("triggered()",) if page_id == -1 else ("loaded()", "cleared()") if object_id == -1 else ("clicked()", "pressed()", "released()", "change()", "valueChanged()")
        if event["signal"] not in allowed:
            raise ValueError(f'Unsupported event signal {event["signal"]}')
        slot = event.get("script", event.get("slot"))
        if "script" in event:
            if not connection.execute("SELECT 1 FROM ScriptList WHERE Name=?", (slot,)).fetchone():
                raise ValueError(f"Unknown user script {slot}")
            # Original editor sample: Slot is the script name, Args is ().
            args = "()"
        elif "args" in event:
            args = system_arguments(connection, slot, event["args"])
        elif slot == "ActivateScreen":
            target = connection.execute("SELECT Name FROM ScreenList WHERE Id=?", (event["page_id"],)).fetchone()
            if not target:
                raise ValueError(f'Unknown target page {event["page_id"]}')
            args = f'({target[0]}#{event["page_id"]}%2)'
        elif slot in ("SetBit", "ResetBit", "SetValue"):
            tag = connection.execute("SELECT Name FROM Tags WHERE Id=?", (event["tag_id"],)).fetchone()
            if not tag:
                raise ValueError(f'Unknown event tag {event["tag_id"]}')
            value = f',{event["value"]}' if slot == "SetValue" else ""
            args = f'({tag[0]}#{event["tag_id"]}%1{value})'
        else:
            raise ValueError(f"Unsupported event slot {slot}")
        next_id = connection.execute('SELECT coalesce(max(Id),0)+1 FROM "function"').fetchone()[0]
        insert(connection, "function", {"Id": next_id, "TableId": page_id, "Sender": object_id,
                                        "Signal": event["signal"], "Slot": slot, "Args": args})


def add_discrete_alarm(connection, item: dict, base: dict):
    """Active-high BOOL alarm, recovering when the tag returns to zero.

    Preserve the selected template's native fields and use TriggerMode=3.
    No acknowledgement latch is added. The actual binding is TriggerTag;
    ConnectionId retains the selected template's representation.
    """
    tag = connection.execute("SELECT * FROM Tags WHERE Id=?", (item["tag_id"],)).fetchone()
    if not tag or tag["DataType"] != 9:
        raise ValueError("Discrete alarm requires an existing BOOL tag")
    category = int(item.get("class_id", 2))
    if not connection.execute("SELECT 1 FROM AlarmClasses WHERE Id=?", (category,)).fetchone():
        raise ValueError(f"Unknown alarm class {category}")
    alarm = dict(base)
    alarm.update({"Id": int(item["id"]), "Number": int(item.get("number", item["id"])),
        "Text": item["text"], "Class": category, "TriggerTag": int(item["tag_id"]),
        "TriggerBit": 0, "TriggerMode": 3, "DataType": 9,
        "Acknowledgment": 0, "HMIAckTag": -1, "HMIAckBit": -1,
        "PLCAckTag": -1, "PLCAckBit": -1, "SortId": float(item["id"])})
    insert(connection, "DiscreteAlarms", alarm)
    localize(connection, "DiscreteAlarms", item["id"], "Text", item["text"])


def add_schedulers(connection, schedulers: list[dict]):
    """SPC6 interval/startup jobs using the editor's native event representation.

    SettingsModule.dll 0x10026CCD maps X Seconds to EventId 1. The editor's
    JobBuilder 0x58F67A stores Description.split('#')[0] in jobs.dat for that
    event. Startup EventId 12 is also present in the installed Timer example.
    """
    for item in schedulers:
        kind = item.get("event", "interval")
        if kind == "interval":
            seconds = item["seconds"]
            if type(seconds) is not int or not 0 < seconds < 2**31:
                raise ValueError("Scheduler seconds must be a positive Int32")
            event_id, event, description = 1, "X Seconds", f"{seconds}#{seconds} s"
        elif kind == "startup":
            event_id, event, description = 12, "Startup", None
        else:
            raise ValueError("Scheduler event must be interval or startup")
        job_id = int(item["id"])
        if job_id <= 0:
            raise ValueError("Scheduler ID must be positive")
        insert(connection, "Schedulers", {"Id": job_id, "Name": item["name"],
            "Event": event, "EventId": event_id, "Description": description,
            "Comment": item.get("comment", ""), "SortId": float(job_id)})
        events = item.get("events")
        if events is None:
            events = [{"script": item["script"]}]
        add_events(connection, -1, job_id, [{"signal": "triggered()", **event} for event in events])


def build(source: Path, output: Path, spec: dict) -> dict:
    source, output = source.resolve(), output.resolve()
    if source == output or output.exists():
        raise ValueError("Output must be a new database path")
    output.parent.mkdir(parents=True, exist_ok=True)
    source_sha = digest(source.read_bytes())
    with connect(source) as original:
        template_id = spec.get("page_template_id")
        template = original.execute("SELECT * FROM ScreenList WHERE Id=?", (template_id,)).fetchone() if template_id is not None else original.execute(
            "SELECT * FROM ScreenList WHERE Id BETWEEN 1 AND 39999 ORDER BY Id LIMIT 1").fetchone()
        if template is None:
            raise ValueError("Source requires a user page template; use project catalog to select one")
        page_template = dict(template)
        control_templates = {row["Id"]: dict(row) for row in original.execute("SELECT * FROM Screen WHERE Id>=0")}
        base_tag = dict(original.execute("SELECT * FROM Tags WHERE Id=-1").fetchone())
        with tempfile.NamedTemporaryFile(prefix="hmi-project-", suffix=".db", dir=output.parent, delete=False) as temp:
            temporary = Path(temp.name)
        target = sqlite3.connect(temporary)
        target.row_factory = sqlite3.Row
        original.backup(target)
    try:
        component_results, resource_writes, created_resources = [], [], []
        with target:
            cleared = clean_minimal(target) if spec.get("minimal") else []
            for item in spec.get("connections", []):
                create_opcua_connection(target, item)
            for item in spec.get("tags", []):
                create_tag(target, item, base_tag)
            for item in spec.get("scripts", []):
                insert(target, "ScriptList", {"Id": int(item["id"]), "Name": item["name"],
                    "Param": None, "Comment": item.get("comment", ""), "Data": qstring(item["source"]),
                    "FolderId": -1, "Password": None})
            from industrial import apply_definitions
            with connect(source) as original:
                industrial_result = apply_definitions(target, spec, original)
            pages = spec.get("pages", [])
            for page in pages:
                if not 1 <= int(page["id"]) < 40000:
                    raise ValueError("User page IDs must be between 1 and 39999")
                row = dict(page_template)
                page_properties = {"templateIds": []}
                if "background_color" in page:
                    page_properties["backgroundBrush"] = page["background_color"]
                row.update({"Id": int(page["id"]), "Name": page["name"], "FolderId": -1, "Password": None,
                            "Data": patch_properties(row["Data"], page_properties)})
                insert(target, "ScreenList", row)
                localize(target, "ScreenList", page["id"], "title", page["name"])
            for page in pages:
                add_events(target, page["id"], -1, page.get("events", []))
                for item in page.get("controls", []):
                    template_id = item.get("template_id", TEMPLATES.get(item.get("kind")))
                    if template_id not in control_templates:
                        raise ValueError(f"Unknown control template {template_id}")
                    row = dict(control_templates[template_id])
                    updates = dict(item.get("properties", {}))
                    if "rect" in item:
                        x, y, width, height = map(float, item["rect"])
                        if width <= 0 or height <= 0:
                            raise ValueError("Control width/height must be positive")
                        updates.update({"geometry": [0., 0., width, height], "pos": [x, y],
                                        "sceneBoundingRect": [x, y, width, height]})
                        # AlarmView compiles its absolute geometry; unlike
                        # graphics controls, the runtime does not emit pos.
                        if row["ClassName"] in ("AlarmView", "TrendView", "RecipeView"):
                            updates["geometry"] = [x, y, width, height]
                        elif row["ClassName"] == "RectItem":
                            updates["rect"] = [0., 0., width, height]
                    if "text" in item:
                        updates["text"] = item["text"]
                    if "tag_id" in item:
                        if not target.execute("SELECT 1 FROM Tags WHERE Id=?", (item["tag_id"],)).fetchone():
                            raise ValueError(f'Unknown binding tag {item["tag_id"]}')
                        updates["tagId"] = int(item["tag_id"])
                    if "isTemplate" in properties(row["Data"]):
                        updates["isTemplate"] = False
                    if "viEnabled" in properties(row["Data"]) and "viEnabled" not in updates:
                        updates["viEnabled"] = False
                    updates["controlName"] = item["name"]
                    row.update({"Id": int(item["id"]), "ScreenId": int(page["id"]), "Name": item["name"],
                                "Data": patch_properties(row["Data"], updates)})
                    for key, tag_id in properties(row["Data"]).items():
                        if key == "tagId" and isinstance(tag_id, int) and tag_id >= 0:
                            if not target.execute("SELECT 1 FROM Tags WHERE Id=?", (tag_id,)).fetchone():
                                raise ValueError(f'Unknown binding tag {tag_id} in {item["name"]}.{key}; supply a valid binding')
                    final_properties = properties(row["Data"])
                    for prefix in ("vi", "wid"):
                        if final_properties.get(prefix + "Enabled"):
                            tag_id = final_properties.get(prefix + "TagId")
                            if not target.execute("SELECT 1 FROM Tags WHERE Id=?", (tag_id,)).fetchone():
                                raise ValueError(f'Unknown animation tag {tag_id} in {item["name"]}')
                    insert(target, "Screen", row)
                    if "text" in item:
                        localize(target, "ScreenScene", item["id"], "text", item["text"])
                    add_events(target, page["id"], item["id"], item.get("events", []))
            if spec.get("components"):
                from components import import_component
                resource_dir = Path(spec.get("resource_dir", output.parent)).resolve()
                for item in spec["components"]:
                    result = import_component(target, item, resource_dir)
                    resource_writes.extend(result.pop("resource_writes"))
                    component_results.append(result)
            for edit in spec.get("edits", []):
                row = target.execute("SELECT * FROM Screen WHERE Id=?", (edit["id"],)).fetchone()
                if not row:
                    raise ValueError(f'Unknown control {edit["id"]}')
                updates = dict(edit.get("properties", {}))
                if "text" in edit:
                    updates["text"] = edit["text"]
                    localize(target, "ScreenScene", edit["id"], "text", edit["text"])
                if "tag_id" in edit:
                    if not target.execute("SELECT 1 FROM Tags WHERE Id=?", (edit["tag_id"],)).fetchone():
                        raise ValueError(f'Unknown binding tag {edit["tag_id"]}')
                    updates["tagId"] = int(edit["tag_id"])
                target.execute("UPDATE Screen SET Data=? WHERE Id=?", (patch_properties(row["Data"], updates), edit["id"]))
            add_schedulers(target, spec.get("schedulers", []))
            start_page_id = spec.get("start_page_id")
            if spec.get("minimal") and start_page_id is None:
                if not pages:
                    raise ValueError("Minimal project requires at least one user page")
                start_page_id = int(pages[0]["id"])
            if start_page_id is not None:
                if not target.execute("SELECT 1 FROM ScreenList WHERE Id=? AND Id BETWEEN 1 AND 39999", (start_page_id,)).fetchone():
                    raise ValueError("Start page does not exist")
                settings = target.execute("SELECT Data FROM ScreenList WHERE Id=-1").fetchone()[0]
                target.execute("UPDATE ScreenList SET Data=? WHERE Id=-1", (patch_properties(settings, {"StartScreen": int(start_page_id)}),))
        if target.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("Output SQLite quick_check failed")
        target.close()
        for destination, data in resource_writes:
            if not destination.exists():
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(data)
                created_resources.append(destination)
        temporary.replace(output)
    except BaseException:
        target.close()
        temporary.unlink(missing_ok=True)
        for destination in created_resources:
            destination.unlink(missing_ok=True)
        raise
    result = summary(output)
    result["build"] = {"source_sha256": source_sha, "spec_sha256": digest(json.dumps(spec, sort_keys=True).encode()),
        "minimal": bool(spec.get("minimal")), "cleared_tables": cleared,
        "industrial": industrial_result, "components": component_results,
        "resources": [str(path) for path, _data in resource_writes],
        "reused": "vendor database schema, project/device settings, system alarm pages/objects, fonts/styles/resources, user/permission configuration; each generated control copies a stated vendor template blob",
        "validation": "SQLite readback only; native project compilation and runtime checks are separate"}
    return result


def load_spec(path: Path) -> dict:
    spec = json.loads(path.read_text(encoding="utf-8-sig"))
    for script in spec.get("scripts", []):
        if "source_file" in script:
            if "source" in script:
                raise ValueError("Script must provide source or source_file, not both")
            script["source"] = (path.parent / script["source_file"]).read_text(encoding="utf-8-sig")
    for component in spec.get("components", []):
        component["source_file"] = str((path.parent / component["source_file"]).resolve())
    if "resource_dir" in spec:
        spec["resource_dir"] = str((path.parent / spec["resource_dir"]).resolve())
    return spec


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("summary")
    inspect.add_argument("--input", type=Path, required=True)
    create = commands.add_parser("build")
    create.add_argument("--input", type=Path, required=True)
    create.add_argument("--output", type=Path, required=True)
    create.add_argument("--spec", type=Path, required=True)
    discover = commands.add_parser("catalog", help="List actual page/control templates and image dependencies")
    discover.add_argument("--input", type=Path, required=True)
    discover.add_argument("--resources", type=Path)
    export = commands.add_parser("component-export", help="Export native controls, bindings and images to one JSON file")
    export.add_argument("--input", type=Path, required=True)
    export.add_argument("--ids", required=True, help="Comma-separated control IDs; Group descendants are included")
    export.add_argument("--resources", type=Path, required=True, help="Source project directory containing images/")
    export.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report", type=Path)
    for command in (inspect, create, discover, export):
        command.add_argument("--report", type=Path, default=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.report:
            output = getattr(args, "output", None)
            if args.report.exists() or args.report.is_symlink() or (
                    output is not None and args.report.resolve() == output.resolve()):
                raise ValueError("Report must use a new path distinct from the output")
        if args.command == "summary":
            result = summary(args.input)
        elif args.command == "build":
            result = build(args.input, args.output, load_spec(args.spec))
        elif args.command == "catalog":
            from components import catalog
            result = catalog(args.input, args.resources)
        else:
            from components import export_component
            result = export_component(args.input, [int(value) for value in args.ids.split(",")], args.resources, args.output)
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            with args.report.open("x", encoding="utf-8") as stream:
                json.dump(result, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
        display = {"database": result["database"], "pages": len(result["pages"]), "objects": len(result["objects"]),
                   "tags": len(result["tags"]), "quick_check": result["quick_check"]} if args.command in ("summary", "build") else result
        print(json.dumps(display, ensure_ascii=False))
    except (ValueError, OSError, sqlite3.Error, struct.error) as error:
        parser.exit(2, f"project: {error}\n")


if __name__ == "__main__":
    main()
