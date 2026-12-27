import importlib.util
from pathlib import Path
import sqlite3
import struct
import zlib

import pytest


SPEC = importlib.util.spec_from_file_location("hmi_reader", Path(__file__).parents[1] / "reader.py")
reader = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(reader)


def ba(value):
    return struct.pack(">I", len(value)) + value


def qs(value):
    return ba(value.encode("utf-16-be"))


def prop(key, type_id, value):
    return qs(key) + struct.pack(">IB", type_id, 0) + value


def rcc(name="1.sr", content=b"example", compressed=True):
    stored = struct.pack(">I", len(content)) + zlib.compress(content) if compressed else content
    payload = ba(stored)
    names = struct.pack(">HI", len(name), 0) + name.encode("utf-16-be")
    # The root name offset is deliberately unusable: it must be ignored.
    tree = struct.pack(">IHII", 0xFFFFFFFF, 2, 1, 1)
    tree += struct.pack(">IHHHI", 0, int(compressed), 0, 0, 0)
    return b"qres" + struct.pack(">4I", 1, 20 + len(payload) + len(names), 20, 20 + len(payload)) + payload + names + tree


def tag_data():
    result = struct.pack(">III", 0, 4, 2)
    for tag_id, name, connection, extra in [(12, "local", 0, True), (1000344, "Application.Demo.Sequence", 9, False)]:
        fixed = bytearray(45)
        struct.pack_into("<I", fixed, 0, tag_id)
        struct.pack_into("<I", fixed, 12, connection)
        result += fixed
        result += b"".join(ba(value.encode("utf-8")) for value in [name, "Sequence", "0", ""])
        result += ba(b"options") + bytes([int(extra)]) + (b"\xff" * 4 if extra else b"")
    return result + b"trailing"


def test_rcc_decodes_qcompress_and_ignores_root_name():
    assert reader.read_rcc(rcc()) == {"1.sr": b"example"}
    assert reader.read_rcc(rcc(compressed=False)) == {"1.sr": b"example"}


def test_rcc_rejects_traversal_and_truncation():
    with pytest.raises(ValueError, match="Invalid RCC component"):
        reader.read_rcc(rcc(name=".."))
    with pytest.raises(ValueError):
        reader.read_rcc(rcc()[:-5])


def test_runtime_tags_preserves_mixed_endian_fields_and_trailing_bytes():
    result = reader.read_tags(tag_data())
    assert result["declared_count"] == result["parsed_count"] == 2
    assert result["tags"][1]["id"] == 1000344
    assert result["tags"][1]["connection_id"] == 9
    assert result["tags"][1]["name"] == "Application.Demo.Sequence"
    assert bytes.fromhex(result["trailing_hex"]) == b"trailing"
    with pytest.raises(ValueError, match="Truncated"):
        reader.read_tags(tag_data()[:110])



def test_page_projection_resolves_direct_tag_binding():
    page = prop("classId", 2, struct.pack(">i", 1)) + prop("objectName", 10, qs("Demo page"))
    page += prop("classId", 2, struct.pack(">i", 13)) + prop("id", 2, struct.pack(">i", 42))
    page += prop("objectName", 10, qs("状态")) + prop("tagId", 2, struct.pack(">i", 123))
    result = reader.read_page("32.sr", page, {123: {"name": "Application.Demo.State"}})
    assert result["name"] == "Demo page"
    assert result["object_count"] == 2
    assert result["objects"][1]["id"] == 42
    assert result["objects"][1]["bindings"] == [{"property": "tagId", "tag_id": 123,
        "tag_name": "Application.Demo.State", "resolved": True}]


def test_sqlite_read_is_read_only_and_redacts_credentials(tmp_path):
    path = tmp_path / "runtime.db"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE Users (Name TEXT, Password TEXT DEFAULT 'example')")
        connection.execute("INSERT INTO Users VALUES ('operator', 'sensitive')")
    before = path.read_bytes()
    result = reader.sqlite_inventory(path)
    assert path.read_bytes() == before
    assert result["integrity_check"] == "ok"
    table = result["tables"][0]
    assert table["columns"][1]["default"] == "[redacted]"
    assert table["rows"] == [{"Name": "operator", "Password": "[redacted]"}]
