from pathlib import Path
import sqlite3
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import components
import project


def prop(name, kind, value):
    return project.qstring(name) + project.variant(kind, value)


def database(path):
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.executescript('''
        CREATE TABLE ScreenList(Id INTEGER PRIMARY KEY,Name TEXT);
        CREATE TABLE Screen(Id INTEGER PRIMARY KEY,ScreenId INTEGER,Name TEXT,ClassName TEXT,Data BLOB);
        CREATE TABLE Tags(Id INTEGER PRIMARY KEY,Name TEXT,ConnectionId INTEGER,DataType INTEGER,Length INTEGER,
            GroupId INTEGER,SortId REAL,Address TEXT,StartValue TEXT,ArrayCount INTEGER DEFAULT 1,DataLogId INTEGER DEFAULT -1);
        CREATE TABLE "function"(Id INTEGER PRIMARY KEY,TableId INTEGER,Sender INTEGER,Signal TEXT,Slot TEXT,Args TEXT);
        CREATE TABLE ScriptList(Id INTEGER PRIMARY KEY,Name TEXT);
        CREATE TABLE Schedulers(Id INTEGER PRIMARY KEY,Name TEXT,Event TEXT,EventId INTEGER,Description TEXT,Comment TEXT,SortId REAL);
        CREATE TABLE i18n(Id INTEGER PRIMARY KEY,ClassName TEXT,RefId TEXT,propName TEXT,i18n_1 TEXT,i18n_2 TEXT,i18n_3 TEXT);
    ''')
    return connection


def source_component(tmp_path):
    source = tmp_path / "source.db"
    with database(source) as connection:
        connection.execute("INSERT INTO ScreenList VALUES(1,'Source')")
        connection.execute("INSERT INTO Tags VALUES(7,'Counter',0,3,2,2,7,'LW 0','19',1,-1)")
        opaque = b"\x91opaque-native\x00\xff"
        section = prop("section", 10, "WidgetItemAnimation")
        for row in [
            {"Id": 10, "ScreenId": 1, "Name": "Group", "ClassName": "Group", "Data": prop("childIds", 10, "11,12,") + section},
            {"Id": 11, "ScreenId": 1, "Name": "Increment", "ClassName": "Button", "Data": prop("iconName", 10, "status.png") + prop("text", 10, "Add") + prop("pos", 26, [2, 3]) + opaque + section},
            {"Id": 12, "ScreenId": 1, "Name": "Value", "ClassName": "NumberIOField", "Data": prop("tagId", 2, 7) + section},
        ]:
            project.insert(connection, "Screen", row)
        connection.execute('INSERT INTO "function" VALUES(1,1,11,\'clicked()\',\'IncreaseValue\',\'(Counter#7%1,1,0)\')')
        connection.execute("INSERT INTO i18n VALUES(1,'ScreenScene','11','text','Add','增加','增加')")
    (tmp_path / "images").mkdir()
    (tmp_path / "images/status.png").write_bytes(b"image-resource-bytes")
    output = tmp_path / "component.json"
    report = components.export_component(source, [10], tmp_path, output)
    assert report["controls"] == 3
    return source, output, opaque


def test_component_cross_project_remaps_group_tags_events_translations_and_image(tmp_path):
    source, component, opaque = source_component(tmp_path)
    target_path = tmp_path / "target.db"
    with database(target_path) as connection:
        connection.execute("INSERT INTO ScreenList VALUES(20,'Destination')")
        result = components.import_component(connection, {"source_file": str(component), "page_id": 20,
            "prefix": "Unit", "id_base": 100, "tag_id_base": 200, "offset": [10, 20],
            "overrides": {"Increment": {"text": "Step", "properties": {"styleSheet": "color: #123456"}}}}, tmp_path / "output")
        group = connection.execute("SELECT Data FROM Screen WHERE Id=100").fetchone()[0]
        button = connection.execute("SELECT Data FROM Screen WHERE Id=101").fetchone()[0]
        number = connection.execute("SELECT Data FROM Screen WHERE Id=102").fetchone()[0]
        assert project.properties(group)["childIds"] == "101,102,"
        assert project.properties(button)["iconName"] == "Unit__status.png"
        assert project.properties(button)["pos"] == [12, 23]
        assert project.properties(button)["text"] == "Step"
        assert opaque in button
        assert project.properties(number)["tagId"] == 200
        assert tuple(connection.execute("SELECT Name,Address,StartValue FROM Tags WHERE Id=200").fetchone()) == ("Unit_Counter", "LW 0", "19")
        assert tuple(connection.execute('SELECT TableId,Sender,Args FROM "function"').fetchone()) == (20, 101, "(Unit_Counter#200%1,1,0)")
        assert connection.execute("SELECT i18n_2 FROM i18n WHERE RefId='101'").fetchone()[0] == "Step"
        assert result["resource_writes"] == [(tmp_path / "output/images/Unit__status.png", b"image-resource-bytes")]
        second = components.import_component(connection, {"source_file": str(component), "page_id": 20,
            "prefix": "Second", "id_base": 110, "tag_id_base": 210}, tmp_path / "output")
        assert second["tag_ids"] == {7: 210}
        assert connection.execute("SELECT Address FROM Tags WHERE Id=210").fetchone()[0] == "LW 1"
    with project.connect(source) as connection:
        assert connection.execute("SELECT Name FROM Tags WHERE Id=7").fetchone()[0] == "Counter"


def test_external_component_binding_requires_explicit_compatible_map(tmp_path):
    source, output, _ = source_component(tmp_path)
    with sqlite3.connect(source) as connection:
        connection.execute("UPDATE Tags SET ConnectionId=5 WHERE Id=7")
    external = tmp_path / "external.json"
    components.export_component(source, [10], tmp_path, external)
    with database(tmp_path / "target.db") as connection:
        connection.execute("INSERT INTO ScreenList VALUES(20,'Destination')")
        connection.execute("INSERT INTO Tags VALUES(40,'Existing',0,3,2,2,40,'LW 2','0',1,-1)")
        item = {"source_file": str(external), "page_id": 20, "prefix": "External"}
        with pytest.raises(ValueError, match="explicit tag_map"):
            components.import_component(connection, item, tmp_path / "output")
        result = components.import_component(connection, item | {"tag_map": {"7": 40}}, tmp_path / "output")
        assert result["tag_ids"] == {7: 40}
        assert connection.execute('SELECT Args FROM "function"').fetchone()[0] == "(Existing#40%1,1,0)"


def test_catalog_reports_real_templates_properties_and_resources(tmp_path):
    source, _, _ = source_component(tmp_path)
    found = components.catalog(source, tmp_path)
    assert found["page_templates"] == [{"id": 1, "name": "Source"}]
    button = next(item for item in found["controls"] if item["template_id"] == 11)
    assert "iconName" in button["writable_properties"]
    assert found["resources"][0]["available"] is True


@pytest.mark.parametrize("class_name,type_id", [("AlarmView", 20), ("TrendView", 20), ("RecipeView", 19)])
def test_component_offset_moves_native_absolute_widget_geometry(tmp_path, class_name, type_id):
    source = tmp_path / "absolute.db"
    with database(source) as connection:
        connection.execute("INSERT INTO ScreenList VALUES(1,'Source')")
        project.insert(connection, "Screen", {"Id": 1, "ScreenId": 1, "Name": "Absolute", "ClassName": class_name,
            "Data": prop("geometry", type_id, [20, 20, 769, 176]) + prop("section", 10, "WidgetItemAnimation")})
    exported = tmp_path / "absolute.json"
    components.export_component(source, [1], tmp_path, exported)
    with database(tmp_path / "target.db") as connection:
        connection.execute("INSERT INTO ScreenList VALUES(2,'Destination')")
        components.import_component(connection, {"source_file": str(exported), "page_id": 2,
            "prefix": "Moved", "offset": [100, 50]}, tmp_path / "output")
        data = connection.execute("SELECT Data FROM Screen").fetchone()[0]
        assert project.properties(data)["geometry"] == [120, 70, 769, 176]
        assert next(item["variant_type"] for item in project.property_candidates(data) if item["key"] == "geometry") == type_id


def test_typed_system_arguments_use_native_reference_encoding_and_reject_wrong_arity(tmp_path):
    with database(tmp_path / "events.db") as connection:
        connection.execute("INSERT INTO Tags VALUES(7,'Counter',0,3,2,2,7,'LW 0','0',1,-1)")
        args = [{"tag_id": 7}, {"tag_id": 7}, {"type": "int", "value": 1}, {"tag_id": 7}]
        assert project.system_arguments(connection, "SetDataRecordToPLC", args) == "(Counter#7%1,Counter#7%1,1,Counter#7%1)"
        with pytest.raises(ValueError, match="signature"):
            project.system_arguments(connection, "SetDataRecordToPLC", args[:-1])
        with pytest.raises(ValueError, match="integral"):
            project.system_arguments(connection, "InvertBitInTag", [{"tag_id": 7}, {"type": "float", "value": 0.5}])


def test_native_integer_geometry_accepts_exact_pixel_values_only():
    original = prop("geometry", 19, [0, 0, 100, 50])
    result = project.patch_properties(original, {"geometry": [10.0, 20.0, 300.0, 150.0]})
    assert project.properties(result)["geometry"] == [10, 20, 300, 150]
    with pytest.raises(ValueError, match="integral coordinates"):
        project.patch_properties(original, {"geometry": [10.5, 20, 300, 150]})


def test_periodic_scheduler_preserves_native_event_and_script_dispatch_format(tmp_path):
    with database(tmp_path / "scheduler.db") as connection:
        connection.execute("INSERT INTO ScriptList VALUES(1,'Tick')")
        project.add_schedulers(connection, [{"id": 9, "name": "FiveSecondTick", "seconds": 5, "script": "Tick"}])
        assert tuple(connection.execute("SELECT EventId,Description FROM Schedulers WHERE Id=9").fetchone()) == (1, "5#5 s")
        assert tuple(connection.execute('SELECT TableId,Sender,Signal,Slot,Args FROM "function"').fetchone()) == (-1, 9, "triggered()", "Tick", "()")
        with pytest.raises(ValueError, match="positive Int32"):
            project.add_schedulers(connection, [{"id": 10, "name": "BadInterval", "seconds": 0, "script": "Tick"}])


@pytest.mark.parametrize("upgraded", [False, True])
def test_opcua_group_works_before_and_after_native_schema_upgrade(tmp_path, upgraded):
    with sqlite3.connect(tmp_path / "connection.db") as connection:
        connection.execute("CREATE TABLE TagList(Id INTEGER PRIMARY KEY,Name TEXT" + (",ConnectionId INTEGER" if upgraded else "") + ")")
        connection.execute("CREATE TABLE Connections(Id INTEGER PRIMARY KEY,Name TEXT,Driver TEXT,Online INTEGER,Data BLOB,Comment TEXT,Interface TEXT,Other BLOB,SortId REAL,TagsTree BLOB,Enabled INTEGER)")
        project.create_opcua_connection(connection, {"kind": "opcua", "id": 10, "group_id": 20,
            "name": "LocalFixture", "endpoint": "opc.tcp://127.0.0.1:4840"})
        assert connection.execute("SELECT Id,Name FROM TagList").fetchone() == (20, "LocalFixture_Tags")
        if upgraded:
            assert connection.execute("SELECT ConnectionId FROM TagList").fetchone()[0] == 10
        assert connection.execute("SELECT TagsTree FROM Connections").fetchone()[0].endswith((20).to_bytes(4, "little"))
