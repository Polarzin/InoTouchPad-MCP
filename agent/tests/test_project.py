import importlib.util
import json
from pathlib import Path
import sqlite3
import struct
import sys

import pytest

TOOL_DIR = Path(__file__).parents[1]
sys.path.insert(0, str(TOOL_DIR))
SPEC = importlib.util.spec_from_file_location("hmi_project", TOOL_DIR / "project.py")
project = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(project)
sys.path.pop(0)


def prop(key, type_id, value):
    return project.qstring(key) + project.variant(type_id, value)


def test_property_patch_preserves_unknown_bytes_and_variant_type():
    unknown = b"\x91\x03opaque-vendor-data\x9a"
    original = prop("text", 10, "原文") + unknown + prop("section", 10, "WidgetItemAnimation") + b"tail"
    updated = project.patch_properties(original, {"text": "新文本较长", "tagId": 123})
    assert updated == prop("text", 10, "新文本较长") + unknown + prop("tagId", 2, 123) + prop("section", 10, "WidgetItemAnimation") + b"tail"
    rectangle = prop("geometry", 19, [0, 0, 10, 20])
    assert project.patch_properties(rectangle, {"geometry": [1, 2, 30, 40]}) == prop("geometry", 19, [1, 2, 30, 40])


def test_ambiguous_property_is_rejected():
    with pytest.raises(ValueError, match="Ambiguous"):
        project.patch_properties(prop("tagId", 2, 1) * 2, {"tagId": 2})


def test_property_patch_does_not_modify_embedded_qbytearray_properties():
    inner = prop("text", 10, "A")
    opaque = project.qstring("opaque") + struct.pack(">IBI", 12, 0, len(inner)) + inner
    section = prop("section", 10, "WidgetItemAnimation")
    assert project.patch_properties(opaque + section, {"text": "Longer text"}) == (
        opaque + prop("text", 10, "Longer text") + section)
    original = opaque + prop("text", 10, "Real text") + section
    assert project.patch_properties(original, {"text": "Replacement"}) == (
        opaque + prop("text", 10, "Replacement") + section)


def test_embedded_qstring_cannot_hide_following_property():
    real_tag = prop("tagId", 2, 1)
    fake_string = project.qstring("text") + struct.pack(">IBI", 10, 0, len(real_tag) + 1)
    opaque = prop("opaque", 12, fake_string)
    data = opaque + real_tag + b"\x00"
    assert [item["offset"] for item in project.property_candidates(data) if item["key"] == "tagId"] == [len(opaque)]

    changed = project.patch_properties(data, {"tagId": 2})
    assert changed == opaque + prop("tagId", 2, 2) + b"\x00"


def test_control_name_qstring_does_not_conflict_with_next_property():
    style = "QSSLineEdit { color: #112233; }"
    data = prop("controlName", 10, "BatchTarget") + prop("styleSheet", 10, style)
    assert [item["key"] for item in project.property_candidates(data)] == ["controlName", "styleSheet"]

    updated_style = "QSSLineEdit { color: #334455; }"
    changed = project.patch_properties(data, {"controlName": "ValueProbe", "styleSheet": updated_style})
    assert changed == prop("controlName", 10, "ValueProbe") + prop("styleSheet", 10, updated_style)


def test_legacy_qbrush_and_overlapping_property_writes_are_rejected():
    brush = project.qstring("backgroundBrush") + struct.pack(">IBB", 66, 0, 1) + project.qcolor("#123456")
    template_ids = prop("templateIds", 11, [f"{i:03d}" for i in range(12)])
    unrelated = prop("keepUnrelated", 10, "must stay")
    with pytest.raises(ValueError, match="Unsupported existing backgroundBrush format"):
        project.patch_properties(brush + template_ids + unrelated,
                                 {"templateIds": [], "backgroundBrush": "#001122"})

    nested = prop("tagId", 2, 1)
    geometry = project.qstring("geometry") + struct.pack(">IB", 20, 0) + nested.ljust(32, b"\x00")
    with pytest.raises(ValueError, match="Overlapping native property spans"):
        project.patch_properties(geometry, {"tagId": 2})


def test_no_pen_rejects_legacy_qpen_and_preserves_current_pen_bytes():
    marker = project.qstring("pen") + struct.pack(">IB", 77, 0)
    legacy_brush = b"\x01" + project.qcolor("#000000")
    legacy = marker + struct.pack(">Bd", 0x51, 2.0) + legacy_brush + struct.pack(">dI", 2.0, 0)
    with pytest.raises(ValueError, match="Unsupported Qt4 QPen layout"):
        project.patch_properties(legacy, {"no_pen": True})

    brush = project.variant(66, "#000000")[5:]
    current = marker + struct.pack(">HBd", 0x51, 0, 2.0) + brush + struct.pack(">dId", 2.0, 0, 0.0)
    changed = project.patch_properties(current, {"no_pen": True})
    assert changed == marker + struct.pack(">HBd", 0x50, 0, 2.0) + current[len(marker) + 11:]
