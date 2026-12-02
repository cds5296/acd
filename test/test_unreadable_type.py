from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from acd.api import ConvertAcdToL5x
from acd.l5x.completeness import IncompleteExportError
from acd.l5x.export_l5x import ExportL5x


@pytest.mark.parametrize("mode", [None, "complete-counted"])
def test_truncated_type_is_not_exported_as_an_empty_user_type(tmp_path, monkeypatch, mode):
    source = Path(__file__).resolve().parents[1] / "resources/ACDTestsWithAOI.ACD"
    build = ExportL5x._build_project
    name = "UnreadableDefinition"

    def with_unreadable_type(export):
        parent, = export._cur.execute("SELECT object_id FROM comps WHERE comp_name='RxDataTypeCollection'").fetchone()
        oid, = export._cur.execute("SELECT max(object_id) + 1 FROM comps").fetchone()
        export._cur.execute("INSERT INTO comps VALUES(?,?,?,?,?,?)", (oid, parent, name, 0, 256, bytes(2)))
        return build(export)

    monkeypatch.setattr(ExportL5x, "_build_project", with_unreadable_type)
    out = tmp_path / "preview.L5X"
    result = ConvertAcdToL5x(source, out, rx_attribute_layout=mode).extract()
    assert any(d["code"] == "type-declaration" and d["owner"] == name for d in result.diagnostics)
    assert all(t.get("Name") != name for t in ET.parse(out).findall("./Controller/DataTypes/DataType"))
    strict = tmp_path / "strict.L5X"
    with pytest.raises(IncompleteExportError):
        ConvertAcdToL5x(source, strict, rx_attribute_layout=mode, allow_incomplete=False).extract()
    assert not strict.exists()
