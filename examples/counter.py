"""Create a synthetic SQLite fixture for the counter styling example only."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))
from project import patch_properties


def create(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(exist_ok=False)
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE ScreenList(Id INTEGER PRIMARY KEY, Name TEXT, FolderId INTEGER);
            CREATE TABLE Screen(Id INTEGER PRIMARY KEY, ScreenId INTEGER, Name TEXT,
                                ClassName TEXT, Data BLOB);
            CREATE TABLE Tags(Id INTEGER PRIMARY KEY, Name TEXT, Address TEXT);
            CREATE TABLE "function"(Id INTEGER PRIMARY KEY, TableId INTEGER, Sender INTEGER,
                                    Signal TEXT, Slot TEXT, Args TEXT);
            CREATE TABLE i18n(Id INTEGER PRIMARY KEY, ClassName TEXT, RefId TEXT, propName TEXT,
                              i18n_1 TEXT, i18n_2 TEXT, i18n_3 TEXT);
            CREATE TABLE Connections(Id INTEGER PRIMARY KEY);
            CREATE TABLE OPCUAClientTags(Id INTEGER PRIMARY KEY);
            CREATE TABLE Schedulers(Id INTEGER PRIMARY KEY);
            CREATE TABLE ScriptList(Id INTEGER PRIMARY KEY);
            CREATE TABLE DiscreteAlarms(Id INTEGER PRIMARY KEY);
            INSERT INTO ScreenList VALUES(1,'Counter',-1);
            INSERT INTO Tags VALUES(-1,'Template',NULL),(7,'Count','LW 0'),(8,'Target','LW 1');
            INSERT INTO "function" VALUES(1,1,103,'clicked()','IncreaseValue','(Count#7%1,1,0)');
        """)
        controls = [
            (101, "Count", "NumberIOField", {"tagId": 7, "editMode": 2, "decimals": 0}),
            (102, "Target", "NumberIOField", {"tagId": 8, "editMode": 1, "decimals": 0}),
            (103, "Increment", "Button", {"text": "+"}),
        ]
        for oid, name, kind, props in controls:
            db.execute("INSERT INTO Screen VALUES(?,1,?,?,?)",
                       (oid, name, kind, patch_properties(b"", props)))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python examples/counter.py <new-database-path>")
    create(Path(sys.argv[1]))
