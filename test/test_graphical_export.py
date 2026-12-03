from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from acd.api import ConvertAcdToL5x


FIXTURE = Path(__file__).resolve().parents[1] / "resources/ACDTestsWithAOI.ACD"


@pytest.mark.parametrize("layout", [None, "complete-counted"])
def test_fbd_sheets_nodes_pins_and_wire_order(tmp_path, layout):
    output = tmp_path / "preview.L5X"
    kwargs = {"rx_attribute_layout": layout} if layout else {}
    result = ConvertAcdToL5x(FIXTURE, output, **kwargs).extract()
    path = ".//Routine[@Name='FBDRoutine']/FBDContent"
    actual = ET.parse(output).find(path)
    native = ET.parse(FIXTURE.with_suffix(".L5X")).find(path)
    assert actual.attrib == native.attrib
    assert [s.attrib for s in actual] == [s.attrib for s in native]
    for sheet, expected in zip(actual, native):
        assert [n.tag for n in sheet] == [n.tag for n in expected]
        for node, reference in zip(sheet, expected):
            # Visibility and text box width are separate unresolved display fields.
            assert node.attrib == {k: v for k, v in reference.attrib.items()
                                   if k not in ("HideDesc", "Width")}
            if node.tag == "TextBox":
                assert node.findtext("Text") == reference.findtext("Text")
    assert sum(len(s.findall("Wire")) for s in actual) == 8
    assert not result.complete
    assert any(d["code"] == "routine-body" and d["owner"].endswith("/FBDRoutine")
               for d in result.diagnostics)


def test_wrong_direction_block_pin_is_diagnosed_through_export(monkeypatch, tmp_path):
    import struct
    from acd.l5x.export_l5x import ExportL5x
    original = ExportL5x._populate_st

    def reverse_input(export):
        cur = export._cur
        rows = cur.execute('SELECT object_id,record FROM nameless').fetchall()
        blocks = {oid for oid, raw in rows if raw[16:20] == struct.pack('<HH', 0x21, 2)}
        for oid, raw in rows:
            if (raw[16:20] == struct.pack('<HH', 0x11, 7)
                    and struct.unpack_from('<II', raw, 32)[0] in blocks):
                cur.execute('UPDATE nameless SET record=? WHERE object_id=?',
                            (raw[:36] + struct.pack('<I', 13), oid))
                break
        original(export)
    monkeypatch.setattr(ExportL5x, '_populate_st', reverse_input)
    output = tmp_path / 'preview.L5X'
    result = ConvertAcdToL5x(FIXTURE, output).extract()
    assert not result.complete
    assert any('wrong direction' in row['reason'] for row in result.diagnostics)
    assert ET.parse(output).find('.//FBDContent') is None
    assert ET.parse(output).find(".//RLLContent/Rung/Text") is not None


@pytest.mark.parametrize("layout", [None, "complete-counted"])
def test_sfc_transition_and_direction_match_native(tmp_path, layout):
    output = tmp_path / "preview.L5X"
    kwargs = {"rx_attribute_layout": layout} if layout else {}
    result = ConvertAcdToL5x(FIXTURE, output, **kwargs).extract()
    actual = ET.parse(output).find(".//SFCContent")
    expected = ET.parse(FIXTURE.with_suffix(".L5X")).find(".//SFCContent")
    assert actual is not None
    assert actual.attrib == expected.attrib
    assert [node.tag for node in actual] == [node.tag for node in expected]
    for node, reference in zip(actual, expected):
        fields = ("FromID", "ToID") if node.tag == "DirectedLink" else (
            "ID", "X", "Y", "Operand", "DescX", "DescY")
        if node.tag == 'Step':
            fields += ('InitialStep', 'HideDesc')
        assert node.attrib == {k: reference.attrib[k] for k in fields}
    lines = [(n.attrib, n.text) for n in actual.findall("Transition/Condition/STContent/Line")]
    assert lines == [(n.attrib, n.text) for n in expected.findall("Transition/Condition/STContent/Line")]
    assert len(lines) == 1 and "DINT = DINT" in lines[0][1]
    assert any(d["code"] == "routine-body" and "initial-step" in d["reason"] for d in result.diagnostics)


def test_foreign_transition_pointer_refuses_chart_but_retains_fbd(tmp_path, monkeypatch):
    from acd.l5x.export_l5x import ExportL5x
    original = ExportL5x._populate_st

    def change_pointer(export):
        rows = export._cur.execute("SELECT object_id, record FROM nameless").fetchall()
        for oid, raw in rows:
            if raw[16:20] == bytes.fromhex("ee 03 01 00"):
                export._cur.execute("UPDATE nameless SET record=? WHERE object_id=?",
                                    (raw[:40] + bytes(4) + raw[44:], oid))
        original(export)

    monkeypatch.setattr(ExportL5x, "_populate_st", change_pointer)
    out = tmp_path / "unreadable.L5X"
    result = ConvertAcdToL5x(FIXTURE, out).extract()
    assert not result.complete
    assert ET.parse(out).find(".//SFCContent") is None
    assert len(ET.parse(out).findall(".//FBDContent/Sheet/Wire")) == 8
    assert any("expression does not match" in d["reason"] for d in result.diagnostics)
