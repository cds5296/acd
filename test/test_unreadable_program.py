from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from acd.api import ConvertAcdToL5x
from acd.l5x.completeness import IncompleteExportError
from acd.l5x.export_l5x import ExportL5x


@pytest.mark.parametrize("mode", [None, "complete-counted"])
def test_unreadable_program_keeps_its_children(tmp_path, monkeypatch, mode):
    source = Path(__file__).resolve().parents[1] / "resources/ACDTestsWithAOI.ACD"
    build = ExportL5x._build_project
    owners = {}

    def unreadable(export):
        name, oid = export._cur.execute(
            "SELECT p.comp_name, p.object_id FROM comps p JOIN comps coll ON coll.object_id=p.parent_id "
            "WHERE coll.comp_name='RxProgramCollection' AND p.record_type=256 LIMIT 1"
        ).fetchone()
        children = export._cur.execute(
            "SELECT r.comp_name FROM comps r JOIN comps coll ON coll.object_id=r.parent_id "
            "WHERE coll.parent_id=? AND coll.comp_name='RxRoutineCollection'", (oid,)
        ).fetchall()
        assert children
        owners[name] = {r for r, in children}
        export._cur.execute("UPDATE comps SET record=? WHERE object_id=?", (bytes(2), oid))
        return build(export)

    monkeypatch.setattr(ExportL5x, "_build_project", unreadable)
    preview = tmp_path / "preview.L5X"
    result = ConvertAcdToL5x(source, preview, rx_attribute_layout=mode).extract()
    doc = ET.parse(preview)
    for name, children in owners.items():
        elem = next(p for p in doc.findall("./Controller/Programs/Program") if p.get("Name") == name)
        assert elem.get("Disabled") is None
        assert {r.get("Name") for r in elem.findall("./Routines/Routine")} == children
        assert any(d["code"] == "program-settings" and d["owner"] == name for d in result.diagnostics)
    strict = tmp_path / "strict.L5X"
    with pytest.raises(IncompleteExportError):
        ConvertAcdToL5x(source, strict, rx_attribute_layout=mode, allow_incomplete=False).extract()
    assert not strict.exists()
