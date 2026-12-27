import csv
import importlib.util
from pathlib import Path
import sqlite3
import struct
import zlib

import pytest

MODULE = importlib.util.spec_from_file_location("industrial", Path(__file__).parents[1] / "industrial.py")
industrial = importlib.util.module_from_spec(MODULE)
MODULE.loader.exec_module(industrial)


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "synthetic.db"
    with sqlite3.connect(path) as c:
        c.executescript('''
        CREATE TABLE Tags(Id INTEGER PRIMARY KEY, Name TEXT, DataType INTEGER, Length INTEGER, ConnectionId INTEGER DEFAULT 0, ArrayCount INTEGER DEFAULT 1,
                          DataLogId INTEGER DEFAULT -1, LoggingCycleId INTEGER, LoggingAcquisitionMode INTEGER);
        INSERT INTO Tags(Id,Name,DataType,Length) VALUES(1,'Trip',9,1),(2,'Level',3,2),(3,'RecipeValue',4,2);
        CREATE TABLE Cycles(Id INTEGER PRIMARY KEY); INSERT INTO Cycles VALUES(3);
        CREATE TABLE i18n(Id INTEGER PRIMARY KEY,ClassName TEXT,RefId TEXT,propName TEXT,i18n_1 TEXT,i18n_2 TEXT,i18n_3 TEXT);
        CREATE TABLE AlarmLogs(Id INTEGER PRIMARY KEY,Name TEXT,NumOfDataRecordsPerLog INTEGER,Path INTEGER,
          LoggingMethod INTEGER,EnableLoggingAtRuntimeStart INTEGER,ResponseAtRuntimeStart INTEGER,SortId REAL);
        CREATE TABLE DataLogs(Id INTEGER PRIMARY KEY,Name TEXT,NumOfDataRecordsPerLog INTEGER,Path INTEGER,
          LoggingMethod INTEGER,EnableLoggingAtRuntimeStart INTEGER,ResponseAtRuntimeStart INTEGER,SortId REAL);
        CREATE TABLE AlarmClasses(Id INTEGER PRIMARY KEY,Name TEXT,DisplayName TEXT,Acknowledgment INTEGER,
          LogId INTEGER,Number INTEGER,SortId REAL,"C color" TEXT,"CD color" TEXT);
        CREATE TABLE AlarmGrade(Id INTEGER PRIMARY KEY,Name TEXT,GradeNumber INTEGER,SortId REAL);
        CREATE TABLE DiscreteAlarms(Id INTEGER PRIMARY KEY,Number INTEGER,Text TEXT,Class INTEGER,TriggerTag INTEGER,
          Acknowledgment INTEGER,DataType INTEGER,SortId REAL,TriggerBit INTEGER,TriggerMode INTEGER,ConnectionId INTEGER,
          HMIAckTag INTEGER,HMIAckBit INTEGER,PLCAckTag INTEGER,PLCAckBit INTEGER,Grade INTEGER);
        CREATE TABLE AnalogAlarms(Id INTEGER PRIMARY KEY,Number INTEGER,Text TEXT,Class INTEGER,TriggerTag INTEGER,
          Acknowledgment INTEGER,DataType INTEGER,SortId REAL,LimitValue TEXT,TriggerMode INTEGER,HysteresisMode INTEGER,Delay INTEGER,Grade INTEGER);
        CREATE TABLE Trends(Id INTEGER,Name TEXT,TrendViewId INTEGER,ScreenNumber INTEGER,TrendTag INTEGER,
          TrendType INTEGER,RecordEntry INTEGER,Pulse REAL,Samples INTEGER,Display INTEGER,LineType INTEGER,BarWidth INTEGER,ForegroundColor TEXT);
        CREATE TABLE RecipeList(Id INTEGER PRIMARY KEY,Name TEXT,DisplayName TEXT,SynchronizeOffline INTEGER,
          SynchronizeConnection INTEGER,NumOfElements INTEGER,NumOfDataRecords INTEGER);
        CREATE TABLE Elements(Id INTEGER,Name TEXT,DisplayName TEXT,TagId INTEGER,DefaultValue TEXT,Decimal INTEGER,
          RecipeId INTEGER,TagType INTEGER,TagLength INTEGER,ArrayCount INTEGER,OldArrayCount INTEGER);
        CREATE TABLE DataRecords(Id INTEGER,Name TEXT,DisplayName TEXT,recipeId INTEGER,UpdateDisplayName INTEGER,Data BLOB);
        ''')
    return path


def test_alarm_acknowledgement_and_history_keep_native_bindings(database):
    spec = {"alarm_logs": [{"id": 8, "name": "AlarmHistory"}],
        "alarm_classes": [{"id": 20, "name": "Stop", "acknowledge": True, "log_id": 8}],
        "alarm_grades": [{"id": 1, "name": "High", "number": 1}],
        "alarms": [
            {"id": 1, "kind": "discrete", "tag_id": 1, "class_id": 20, "text": "Guard open", "grade_id": 1},
            {"id": 2, "kind": "analog", "tag_id": 2, "class_id": 20, "text": "Level high", "limit": 10, "comparison": ">="}]}
    with industrial.connect(database, False) as c:
        industrial.apply_definitions(c, spec)
        trip = dict(c.execute("SELECT * FROM DiscreteAlarms").fetchone())
        assert (trip["TriggerTag"], trip["TriggerMode"], trip["Acknowledgment"], trip["Grade"]) == (1, 3, 1, 1)
        high = dict(c.execute("SELECT * FROM AnalogAlarms").fetchone())
        assert (high["TriggerTag"], high["LimitValue"], high["TriggerMode"], high["Acknowledgment"]) == (2, "10#1", 4, 1)
        assert c.execute("SELECT LogId FROM AlarmClasses").fetchone()[0] == 8
        assert c.execute("SELECT ResponseAtRuntimeStart FROM AlarmLogs").fetchone()[0] == 0
        industrial.add_alarms(c, {"alarms": [{"id": 3, "tag_id": 1, "class_id": 20, "text": "Legacy BOOL"}]})
        assert c.execute("SELECT Acknowledgment FROM DiscreteAlarms WHERE Id=3").fetchone()[0] == 0


def test_history_trend_requires_the_tags_actual_log(database):
    with industrial.connect(database, False) as c:
        industrial.add_trends(c, {"data_logs": [{"id": 1, "name": "Values", "tag_ids": [2]}],
            "trends": [{"id": 1, "name": "Level", "view_id": 100, "page_id": 10, "tag_id": 2, "kind": "history"}]})
        trend = dict(c.execute("SELECT * FROM Trends").fetchone())
        assert (trend["TrendType"], trend["RecordEntry"], trend["TrendTag"], trend["ScreenNumber"], trend["TrendViewId"]) == (3, 1, 2, 10, 100)
        assert tuple(c.execute("SELECT DataLogId,LoggingCycleId,LoggingAcquisitionMode FROM Tags WHERE Id=2").fetchone()) == (1, 3, 2)
        industrial.add_log(c, "DataLogs", {"id": 2, "name": "Other"})
        with pytest.raises(ValueError, match="same data log"):
            industrial.add_trends(c, {"trends": [{"id": 2, "name": "Wrong", "view_id": 100, "page_id": 10, "tag_id": 2, "kind": "history", "log_id": 2}]})


def test_recipe_encoding_matches_int16_record_layout():
    elements = [{"Name": str(i), "TagType": 3, "TagLength": 2, "ArrayCount": 1} for i in range(5)]
    # Construct a known signed little-endian record without redistributing any example files.
    values = [-5, 3, 0, 1000, 19]
    raw = struct.pack("<5h", *values)
    record = struct.pack(">I", len(raw)) + zlib.compress(raw)
    assert industrial.decode_record(elements, record) == values
    assert industrial.encode_record(elements, values) == record


def test_recipe_integer_storage_preserves_int64_and_rejects_overflow():
    elements = [{"Name": "Counter", "TagType": 15, "TagLength": 8, "ArrayCount": 1}]
    exact = 2**63 - 1
    assert industrial.decode_record(elements, industrial.encode_record(elements, [exact])) == [exact]
    with pytest.raises(ValueError, match="out of range"):
        industrial.encode_record(elements, [exact + 1])
    with pytest.raises(ValueError, match="integer value"):
        industrial.encode_record(elements, ["1.25"])


def test_recipe_csv_round_trip_preserves_record_ids_and_source(database, tmp_path):
    with industrial.connect(database, False) as c:
        industrial.add_recipes(c, {"recipes": [{"id": 1, "name": "Recipe", "elements": [
            {"id": 1, "name": "Setpoint", "tag_id": 3}], "records": [
            {"id": 7, "name": "Slow", "values": [25]}, {"id": 9, "name": "Fast", "values": [80]}]}]})
    original = database.read_bytes()
    csv_file = tmp_path / "records.csv"
    industrial.export_recipe_csv(database, 1, csv_file)
    with csv_file.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.reader(stream))
    assert rows == [["#Version:0.1 ID:1 Mode:1 DO NOT edit this line!"], ["名称", "Slow", "Fast"], ["Setpoint", "25", "80"]]
    rows[2][1] = "35"
    with csv_file.open("w", encoding="utf-8-sig", newline="") as stream:
        csv.writer(stream).writerows(rows)
    output = tmp_path / "changed.db"
    industrial.import_recipe_csv(database, 1, csv_file, output)
    with industrial.connect(output) as c:
        _, _, records = industrial.recipe_rows(c, 1)
    assert [(row["Id"], row["values"]) for row in records] == [(7, [35]), (9, [80])]
    assert database.read_bytes() == original


def test_recipe_csv_mismatched_identity_creates_no_output(database, tmp_path):
    bad = tmp_path / "wrong.csv"
    bad.write_text("#Version:0.1 ID:2 Mode:1 DO NOT edit this line!\n名称,Test\nSetpoint,3\n", encoding="utf-8")
    output = tmp_path / "output.db"
    with pytest.raises(ValueError, match="matching recipe ID"):
        industrial.import_recipe_csv(database, 1, bad, output)
    assert not output.exists()


def test_recipe_array_tag_is_rejected_before_creating_records(database):
    with industrial.connect(database, False) as connection:
        connection.execute("UPDATE Tags SET ArrayCount=3 WHERE Id=3")
        spec = {"recipes": [{"id": 1, "name": "ArrayRecipe", "elements": [
            {"id": 1, "name": "Setpoint", "tag_id": 3}],
            "records": [{"id": 1, "name": "One", "values": [25]}]}]}
        with pytest.raises(ValueError, match="scalar tag.*ArrayCount=3"):
            industrial.add_recipes(connection, spec)
        for table in ("RecipeList", "Elements", "DataRecords"):
            assert connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0


def test_recipe_labels_use_native_recipe_scoped_translation_keys(database, tmp_path):
    with industrial.connect(database, False) as connection:
        industrial.add_recipes(connection, {"recipes": [
            {"id": 1, "name": "One", "elements": [{"id": 1, "name": "Setpoint", "display_name": "Target", "tag_id": 3}],
             "records": [{"id": 7, "name": "Slow", "display_name": "Slow mode", "values": [25]},
                         {"id": 9, "name": "Fast", "display_name": "Fast mode", "values": [80]}]},
            {"id": 2, "name": "Two", "elements": [{"id": 1, "name": "Other", "tag_id": 3}],
             "records": [{"id": 7, "name": "Second", "values": [50]}]}]})
        labels = {(row["ClassName"], row["RefId"]): row["i18n_2"] for row in connection.execute("SELECT * FROM i18n")}
        # Native recipe.db uses Elements<recipeId> / DataRecords<recipeId> contexts.
        assert labels[("Elements1", "1")] == "Target"
        assert labels[("Elements2", "1")] == "Other"
        assert labels[("DataRecords1", "7")] == "Slow mode"
        assert labels[("DataRecords2", "7")] == "Second"
    csv_file, output = tmp_path / "renamed.csv", tmp_path / "renamed.db"
    industrial.export_recipe_csv(database, 1, csv_file)
    with csv_file.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.reader(stream))
    rows[1][2] = "Turbo"
    with csv_file.open("w", encoding="utf-8-sig", newline="") as stream:
        csv.writer(stream).writerows(rows)
    industrial.import_recipe_csv(database, 1, csv_file, output)
    with industrial.connect(output) as connection:
        labels = {(row["ClassName"], row["RefId"]): row["i18n_2"] for row in connection.execute("SELECT * FROM i18n")}
        assert labels[("DataRecords1", "7")] == "Slow mode"
        assert labels[("DataRecords1", "10")] == "Turbo"
        assert ("DataRecords1", "9") not in labels
        assert labels[("DataRecords2", "7")] == "Second"


def test_native_history_read_and_csv_keep_original_time_and_values(tmp_path):
    path = tmp_path / "history.db"
    with sqlite3.connect(path) as connection:
        connection.execute('CREATE TABLE "Data history" (Time TEXT,TagId INTEGER,Value REAL)')
        connection.executemany('INSERT INTO "Data history" VALUES(?,?,?)',
            [("2026-11-08 12:00:00", 2, 20), ("2026-11-08 12:00:01", 2, 80)])
    original = path.read_bytes()
    inventory = industrial.history_tables(path)
    assert inventory["tables"][0]["name"] == "Data history"
    assert inventory["tables"][0]["rows"] == 2
    limited = industrial.history_read(path, "Data history", 1)
    assert limited["truncated"] and limited["rows"][0]["Time"] == "2026-11-08 12:00:00"
    output = tmp_path / "history.csv"
    result = industrial.history_read(path, "Data history", 10, output)
    assert not result["truncated"]
    with output.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert [row["Value"] for row in rows] == ["20.0", "80.0"]
    assert rows[1]["Time"] == "2026-11-08 12:00:01"
    assert path.read_bytes() == original
    with pytest.raises(ValueError, match="Unknown history table"):
        industrial.history_read(path, 'Data history"; DROP TABLE "Data history')
