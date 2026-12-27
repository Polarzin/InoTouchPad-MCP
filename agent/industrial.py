"""Native alarm, trend and recipe definitions for editable InoTouchPad project databases.

The columns and record representation come from the installed vendor examples
Analog_alarms, AlarmLog, Trend, recipe and Recipe_func. SQLite defaults retain
the input project's version-specific settings; no vendor files are embedded.
"""
from __future__ import annotations

import argparse
import csv
from decimal import Decimal, InvalidOperation
import json
import math
from pathlib import Path
import sqlite3
import struct
import zlib
from xml.sax.saxutils import escape


# Native tag buffers use little-endian values; recipe Data is qCompress(buffer).
SCALAR_FORMATS = {3: "h", 4: "H", 5: "i", 6: "I", 7: "f", 8: "d", 9: "B", 15: "q"}


def connect(path: Path, readonly=True):
    connection = sqlite3.connect(Path(path).resolve().as_uri() + ("?mode=ro" if readonly else "?mode=rw"), uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def insert(connection, table, values):
    quote = lambda text: '"' + text.replace('"', '""') + '"'
    connection.execute(f'INSERT INTO {quote(table)} ({",".join(map(quote, values))}) '
                       f'VALUES ({",".join("?" for _ in values)})', list(values.values()))


def localized(text):
    return "<i18n>" + "".join(f"<text lang='i18n_{n}'>{escape(str(text))}</text>" for n in (1, 2, 3)) + "</i18n>"


def translation(connection, table, row_id, field, text):
    connection.execute("DELETE FROM i18n WHERE ClassName=? AND RefId=? AND propName=?", (table, str(row_id), field))
    insert(connection, "i18n", {"Id": connection.execute("SELECT coalesce(max(Id),0)+1 FROM i18n").fetchone()[0],
        "ClassName": table, "RefId": str(row_id), "propName": field,
        "i18n_1": str(text), "i18n_2": str(text), "i18n_3": str(text)})


def require_row(connection, table, row_id):
    row = connection.execute(f'SELECT * FROM "{table}" WHERE Id=?', (int(row_id),)).fetchone()
    if row is None:
        raise ValueError(f"Unknown {table} ID {row_id}")
    return dict(row)


def add_log(connection, table, item):
    insert(connection, table, {"Id": int(item["id"]), "Name": item["name"],
        "NumOfDataRecordsPerLog": int(item.get("capacity", 5000)), "Path": 0,
        "LoggingMethod": 2, "EnableLoggingAtRuntimeStart": 1,
        "ResponseAtRuntimeStart": int(bool(item.get("reset_on_start", False))),
        "SortId": float(item["id"])})


def add_alarms(connection, spec):
    for item in spec.get("alarm_logs", []):
        add_log(connection, "AlarmLogs", item)
    for item in spec.get("alarm_classes", []):
        log_id = int(item.get("log_id", -1))
        if log_id >= 0:
            require_row(connection, "AlarmLogs", log_id)
        values = {"Id": int(item["id"]), "Name": item["name"],
            "DisplayName": localized(item.get("display_name", item["name"])),
            "Acknowledgment": int(bool(item.get("acknowledge", False))), "LogId": log_id,
            "Number": int(item.get("number", item["id"])), "SortId": float(item["id"])}
        if "color" in item:
            values.update({"C color": item["color"], "CD color": item["color"]})
        # Classes supplied in the spec replace the corresponding template class.
        connection.execute("DELETE FROM AlarmClasses WHERE Id=?", (values["Id"],))
        insert(connection, "AlarmClasses", values)
        translation(connection, "AlarmClasses", item["id"], "DisplayName", item.get("display_name", item["name"]))
    for item in spec.get("alarm_grades", []):
        if not connection.execute("SELECT 1 FROM sqlite_master WHERE name='AlarmGrade'").fetchone():
            raise ValueError("Alarm grades require an upgraded native project with AlarmGrade")
        insert(connection, "AlarmGrade", {"Id": int(item["id"]), "Name": item["name"],
            "GradeNumber": int(item["number"]), "SortId": float(item["id"])})
    for item in spec.get("alarms", []):
        tag = require_row(connection, "Tags", item["tag_id"])
        category = require_row(connection, "AlarmClasses", item.get("class_id", 2))
        kind = item.get("kind", "discrete")
        table = {"discrete": "DiscreteAlarms", "analog": "AnalogAlarms"}.get(kind)
        if table is None:
            raise ValueError("Alarm kind must be discrete or analog")
        values = {"Id": int(item["id"]), "Number": int(item.get("number", item["id"])),
            "Text": localized(item["text"]), "Class": category["Id"], "TriggerTag": tag["Id"],
            "Acknowledgment": int(bool(item.get("acknowledge", category["Acknowledgment"] if "kind" in item else False))),
            "DataType": tag["DataType"], "SortId": float(item["id"])}
        if kind == "discrete":
            if tag["DataType"] != 9:
                raise ValueError("Discrete alarms currently require a BOOL tag")
            values.update({"TriggerBit": 0, "TriggerMode": 3, "ConnectionId": int(tag["ConnectionId"] > 0),
                           "HMIAckTag": -1, "HMIAckBit": -1, "PLCAckTag": -1, "PLCAckBit": -1})
            for key, prefix in (("hmi_ack_tag_id", "HMI"), ("plc_ack_tag_id", "PLC")):
                if key in item:
                    ack = require_row(connection, "Tags", item[key])
                    if ack["DataType"] != 9:
                        raise ValueError("Alarm acknowledgement tag must be BOOL")
                    values[prefix + "AckTag"], values[prefix + "AckBit"] = ack["Id"], 0
        else:
            if tag["DataType"] not in SCALAR_FORMATS or tag["DataType"] == 9:
                raise ValueError("Analog alarms require a numeric tag")
            comparison = item.get("comparison", ">")
            if comparison not in ("<", ">", "==", "<=", ">="):
                raise ValueError("Unsupported alarm comparison")
            limit = item["limit"]
            if isinstance(limit, bool) or not isinstance(limit, (int, float)) or not math.isfinite(limit):
                raise ValueError("Alarm limit must be a finite number")
            values.update({"LimitValue": f"{limit}#1", "TriggerMode": ("<", ">", "==", "<=", ">=").index(comparison),
                "HysteresisMode": 0, "Delay": int(item.get("delay", 0))})
        if "grade_id" in item:
            require_row(connection, "AlarmGrade", item["grade_id"])
            values["Grade"] = int(item["grade_id"])
        insert(connection, table, values)
        translation(connection, table, item["id"], "Text", item["text"])


def add_trends(connection, spec):
    for item in spec.get("data_logs", []):
        add_log(connection, "DataLogs", item)
        cycle = int(item.get("cycle_id", 3))
        require_row(connection, "Cycles", cycle)
        mode = {"change": 0, "demand": 1, "cyclic": 2}.get(item.get("mode", "cyclic"))
        if mode is None:
            raise ValueError("Log mode must be change, demand or cyclic")
        for tag_id in item["tag_ids"]:
            require_row(connection, "Tags", tag_id)
            connection.execute("UPDATE Tags SET DataLogId=?,LoggingCycleId=?,LoggingAcquisitionMode=? WHERE Id=?",
                               (item["id"], cycle, mode, tag_id))
    for item in spec.get("trends", []):
        tag = require_row(connection, "Tags", item["tag_id"])
        if tag["DataType"] not in SCALAR_FORMATS:
            raise ValueError("Trend requires a scalar numeric tag")
        kind = item.get("kind", "realtime")
        if kind not in ("realtime", "history"):
            raise ValueError("Trend kind must be realtime or history")
        log_id = int(item.get("log_id", tag["DataLogId"])) if kind == "history" else -1
        if kind == "history":
            require_row(connection, "DataLogs", log_id)
            if log_id != tag["DataLogId"]:
                raise ValueError("History trend and tag must use the same data log")
        period = float(item.get("period_s", 1))
        if not 0.1 <= period <= 65530:
            raise ValueError("Trend period_s must be within 0.1..65530")
        insert(connection, "Trends", {"Id": int(item["id"]), "Name": item["name"],
            "TrendViewId": int(item["view_id"]), "ScreenNumber": int(item["page_id"]),
            "TrendTag": tag["Id"], "TrendType": 2 if kind == "realtime" else 3,
            "RecordEntry": log_id, "Pulse": period, "Samples": int(item.get("samples", 100)),
            "Display": 3, "LineType": 1, "BarWidth": 1,
            "ForegroundColor": item.get("color", "#0066cc")})


def scalar_format(element):
    kind, length = int(element["TagType"]), int(element["TagLength"])
    code = SCALAR_FORMATS.get(kind)
    if code is None or struct.calcsize("<" + code) != length or int(element.get("ArrayCount", 1)) != 1:
        raise ValueError("Recipe records currently support scalar numeric elements with native lengths")
    return code


def encode_record(elements, values):
    if len(values) != len(elements):
        raise ValueError("Recipe record must contain one value for each element")
    parts = []
    for element, value in zip(elements, values):
        code = scalar_format(element)
        if code in ("f", "d"):
            value = float(value)
            if not math.isfinite(value):
                raise ValueError("Recipe value must be finite")
        else:
            try:
                numeric = Decimal(str(int(value) if isinstance(value, bool) else value))
            except InvalidOperation as error:
                raise ValueError("Integer recipe element requires an integer value") from error
            if not numeric.is_finite() or numeric != numeric.to_integral_value():
                raise ValueError("Integer recipe element requires an integer value")
            value = int(numeric)
            if int(element["TagType"]) == 9 and value not in (0, 1):
                raise ValueError("BOOL recipe value must be 0 or 1")
        try:
            parts.append(struct.pack("<" + code, value))
        except (struct.error, OverflowError) as error:
            raise ValueError(f"Recipe value out of range for {element['Name']}") from error
    raw = b"".join(parts)
    return struct.pack(">I", len(raw)) + zlib.compress(raw)


def decode_record(elements, data):
    raw = zlib.decompress(data[4:])
    codes = [scalar_format(element) for element in elements]
    expected = struct.calcsize("<" + "".join(codes))
    if len(raw) != expected or struct.unpack(">I", data[:4])[0] != expected:
        raise ValueError("Recipe record length does not match its elements")
    return list(struct.unpack("<" + "".join(codes), raw))


def add_recipes(connection, spec):
    for item in spec.get("recipes", []):
        recipe_id = int(item["id"])
        elements = []
        for index, element in enumerate(item["elements"], 1):
            tag = require_row(connection, "Tags", element["tag_id"])
            if int(tag["ArrayCount"]) != 1:
                raise ValueError(f"Recipe element {element['name']} requires a scalar tag; "
                                 f"tag {tag['Name']} has ArrayCount={tag['ArrayCount']}")
            row = {"Id": int(element.get("id", index)), "Name": element["name"],
                "DisplayName": localized(element.get("display_name", element["name"])),
                "TagId": tag["Id"], "DefaultValue": str(element.get("default", 0)),
                "Decimal": int(element.get("decimals", 0)), "RecipeId": recipe_id,
                "TagType": tag["DataType"], "TagLength": tag["Length"], "ArrayCount": 1, "OldArrayCount": 1}
            scalar_format(row)
            elements.append(row)
        if not elements or len({element["Id"] for element in elements}) != len(elements):
            raise ValueError("Recipe needs elements with unique IDs")
        if [element["Id"] for element in elements] != sorted(element["Id"] for element in elements):
            raise ValueError("Recipe elements must be ordered by ID to match native record storage")
        records = item.get("records", [])
        if len({int(record["id"]) for record in records}) != len(records):
            raise ValueError("Recipe record IDs must be unique")
        insert(connection, "RecipeList", {"Id": recipe_id, "Name": item["name"],
            "DisplayName": localized(item.get("display_name", item["name"])),
            "SynchronizeOffline": int(item.get("synchronize_flags", 3)), "SynchronizeConnection": -1,
            "NumOfElements": len(elements), "NumOfDataRecords": len(records)})
        translation(connection, "RecipeList", recipe_id, "DisplayName", item.get("display_name", item["name"]))
        for element, definition in zip(elements, item["elements"]):
            insert(connection, "Elements", element)
            translation(connection, f"Elements{recipe_id}", element["Id"], "DisplayName",
                        definition.get("display_name", definition["name"]))
        for record in records:
            insert(connection, "DataRecords", {"Id": int(record["id"]), "Name": record["name"],
                "DisplayName": localized(record.get("display_name", record["name"])), "recipeId": recipe_id,
                "UpdateDisplayName": 0, "Data": encode_record(elements, record["values"])})
            translation(connection, f"DataRecords{recipe_id}", record["id"], "DisplayName",
                        record.get("display_name", record["name"]))


def apply_definitions(connection, spec, original=None):
    """Called by project.build after tags/scripts, before page controls."""
    add_alarms(connection, spec)
    add_trends(connection, spec)
    add_recipes(connection, spec)
    return {name: len(spec.get(name, [])) for name in ("alarms", "data_logs", "trends", "recipes")}


def recipe_rows(connection, recipe_id):
    recipe = require_row(connection, "RecipeList", recipe_id)
    elements = [dict(row) for row in connection.execute("SELECT * FROM Elements WHERE RecipeId=? ORDER BY Id", (recipe_id,))]
    records = [dict(row) for row in connection.execute("SELECT * FROM DataRecords WHERE RecipeId=? ORDER BY Id", (recipe_id,))]
    for record in records:
        record["values"] = decode_record(elements, record.pop("Data"))
    return recipe, elements, records


def export_recipe_csv(database, recipe_id, output):
    """Write the vendor record CSV layout (help 10.2.4, mode 1)."""
    with connect(database) as connection:
        recipe, elements, records = recipe_rows(connection, recipe_id)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow([f"#Version:0.1 ID:{recipe_id} Mode:1 DO NOT edit this line!"])
        writer.writerow(["名称", *[row["Name"] for row in records]])
        for index, element in enumerate(elements):
            writer.writerow([element["Name"], *[row["values"][index] for row in records]])
    return {"output": str(output.resolve()), "recipe_id": recipe["Id"], "records": len(records), "elements": len(elements)}


def import_recipe_csv(database, recipe_id, source, output):
    """Import record CSV to a new editable database; retain the source project."""
    with Path(source).open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.reader(stream))
    if len(rows) < 3 or rows[0] != [f"#Version:0.1 ID:{recipe_id} Mode:1 DO NOT edit this line!"]:
        raise ValueError("CSV must be native recipe records mode 1 with matching recipe ID")
    output = Path(output)
    if output.exists():
        raise FileExistsError(output)
    with connect(database) as original:
        recipe, elements, records = recipe_rows(original, recipe_id)
        if len(rows[1]) < 2 or len(rows) != len(elements) + 2:
            raise ValueError("Recipe CSV dimensions do not match the recipe")
        names = rows[1][1:]
        if len(set(names)) != len(names) or any(not name for name in names):
            raise ValueError("Recipe CSV record names must be nonempty and unique")
        for row, element in zip(rows[2:], elements):
            if len(row) != len(names) + 1 or row[0] != element["Name"]:
                raise ValueError("Recipe CSV element names/order do not match the recipe")
        by_name = {record["Name"]: record for record in records}
        next_id = max((record["Id"] for record in records), default=0) + 1
        encoded = []
        for column, name in enumerate(names, 1):
            record_id = by_name[name]["Id"] if name in by_name else next_id
            if name not in by_name:
                next_id += 1
            display_name = by_name[name]["DisplayName"] if name in by_name else localized(name)
            encoded.append({"Id": record_id, "Name": name, "DisplayName": display_name,
                "recipeId": recipe_id, "UpdateDisplayName": 0,
                "Data": encode_record(elements, [row[column] for row in rows[2:]])})
        output.parent.mkdir(parents=True, exist_ok=True)
        target = sqlite3.connect(output)
        try:
            original.backup(target)
            with target:
                target.execute("DELETE FROM DataRecords WHERE RecipeId=?", (recipe_id,))
                translation_class = f"DataRecords{recipe_id}"
                ids = [str(row["Id"]) for row in encoded]
                target.execute("DELETE FROM i18n WHERE ClassName=? AND propName='DisplayName' "
                               f"AND RefId NOT IN ({','.join('?' for _ in ids)})", [translation_class, *ids])
                for row in encoded:
                    insert(target, "DataRecords", row)
                    if not target.execute("SELECT 1 FROM i18n WHERE ClassName=? AND RefId=? AND propName='DisplayName'",
                                          (translation_class, str(row["Id"]))).fetchone():
                        translation(target, translation_class, row["Id"], "DisplayName", row["Name"])
                target.execute("UPDATE RecipeList SET NumOfDataRecords=? WHERE Id=?", (len(encoded), recipe_id))
        except BaseException:
            target.close()
            output.unlink(missing_ok=True)
            raise
        target.close()
    return {"output": str(output.resolve()), "recipe_id": recipe_id, "records": len(encoded)}


def history_tables(database):
    """Inspect an explicitly selected native history SQLite file read-only."""
    with connect(database) as connection:
        connection.execute("BEGIN")
        result = []
        for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
            name = row[0]
            quoted = '"' + name.replace('"', '""') + '"'
            result.append({"name": name,
                "columns": [{"name": column[1], "type": column[2]} for column in connection.execute(f"PRAGMA table_info({quoted})")],
                "rows": connection.execute(f"SELECT count(*) FROM {quoted}").fetchone()[0]})
    return {"database": str(Path(database).resolve()), "tables": result}


def history_read(database, table, limit=1000, output=None):
    """Return original column names/values, including native timestamp fields."""
    if not 1 <= limit <= 100000:
        raise ValueError("History limit must be within 1..100000")
    with connect(database) as connection:
        # The simulator may append while queried. Count and rows share one view.
        connection.execute("BEGIN")
        if not connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            raise ValueError(f"Unknown history table {table}")
        quoted = '"' + table.replace('"', '""') + '"'
        total = connection.execute(f"SELECT count(*) FROM {quoted}").fetchone()[0]
        cursor = connection.execute(f"SELECT * FROM {quoted} LIMIT ?", (limit,))
        columns = [column[0] for column in cursor.description]
        rows = [{column: value.hex() if isinstance(value, bytes) else value for column, value in zip(columns, row)}
                for row in cursor]
    result = {"database": str(Path(database).resolve()), "table": table, "columns": columns,
              "total_rows": total, "returned_rows": len(rows), "truncated": total > len(rows), "rows": rows}
    if output is not None:
        output = Path(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=columns)
            writer.writeheader()
            writer.writerows(rows)
        result["output"] = str(output.resolve())
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("recipe-export", "recipe-import", "recipe-read"):
        command = commands.add_parser(name)
        command.add_argument("--input", type=Path, required=True)
        command.add_argument("--recipe-id", type=int, required=True)
        if name != "recipe-read":
            command.add_argument("--output", type=Path, required=True)
        if name == "recipe-import":
            command.add_argument("--csv", type=Path, required=True)
    history = commands.add_parser("history")
    history.add_argument("--input", type=Path, required=True)
    history.add_argument("--table")
    history.add_argument("--limit", type=int, default=1000)
    history.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.command == "history":
        if args.output and not args.table:
            parser.error("History CSV export requires --table")
        result = history_read(args.input, args.table, args.limit, args.output) if args.table else history_tables(args.input)
    elif args.command == "recipe-export":
        result = export_recipe_csv(args.input, args.recipe_id, args.output)
    elif args.command == "recipe-import":
        result = import_recipe_csv(args.input, args.recipe_id, args.csv, args.output)
    else:
        with connect(args.input) as connection:
            recipe, elements, records = recipe_rows(connection, args.recipe_id)
        recipe.pop("Password", None)
        result = {"recipe": recipe, "elements": elements, "records": records}
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
