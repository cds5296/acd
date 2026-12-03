from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from acd.api import ConvertAcdToL5x
from acd.l5x.export_l5x import ExportL5x


@pytest.mark.parametrize("mode", [None, "complete-counted"])
@pytest.mark.parametrize("unsupported", [False, True])
def test_owned_fbd_box_without_readable_text(tmp_path, monkeypatch, mode, unsupported):
    source = Path(__file__).resolve().parents[1] / "resources/ACDTestsWithAOI.ACD"
    original = ExportL5x._populate_st

    def alter_note_properties(export):
        statement = "UPDATE comments SET record_type=999" if unsupported else "DELETE FROM comments"
        changed = export._cur.execute(statement + " WHERE tag_reference GLOB 'MD_*'")
        assert changed.rowcount > 0
        return original(export)

    monkeypatch.setattr(ExportL5x, "_populate_st", alter_note_properties)
    dest = tmp_path / "preview.L5X"
    options = {"rx_attribute_layout": mode} if mode else {}
    result = ConvertAcdToL5x(source, dest, **options).extract()
    path = ".//Routine[@Name='FBDRoutine']/FBDContent/Sheet"
    expected = ET.parse(source.with_suffix(".L5X")).findall(path)
    actual = ET.parse(dest).findall(path)
    assert len(actual) == len(expected)
    assert any(s.find("TextBox") is not None for s in expected)
    for native, sheet in zip(expected, actual):
        boxes = sheet.findall("TextBox")
        if unsupported:
            assert not boxes
            assert sheet.find("Attachment") is None
        else:
            assert [b.attrib for b in boxes] == [
                {key: b.get(key) for key in ("ID", "X", "Y")} for b in native.findall("TextBox")]
            assert all(b.find("Text") is None for b in boxes)
            assert [v.attrib for v in sheet.findall("Attachment")] == [
                v.attrib for v in native.findall("Attachment")]
    assert not result.complete
    assert any("drawing text" in str(d) and d["owner"].endswith("/FBDRoutine")
               for d in result.diagnostics)
