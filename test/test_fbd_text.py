import sqlite3
import struct
import pytest
from acd.l5x.fbd_text import sheet_text


def test_text_selector_needs_scope_routine_and_sheet_endpoints():
    db = sqlite3.connect(':memory:')
    db.executescript("CREATE TABLE comps(object_id,record_type,record);"
                     "CREATE TABLE nameless(parent_id,object_id,record);"
                     "CREATE TABLE comments(parent, member_ref, record_type, rung_content, tag_reference, record_string);")
    raw = bytearray(18)
    struct.pack_into('<5H',raw,8,53,0x68,2,0x6d,8)
    db.execute('INSERT INTO comps VALUES(1,256,?)',(raw,))
    for parent,oid,kind,rev,label,body in [
        (3,4,0x83,0,0,b''),(3,5,0x87,0,0,b''),
        (4,6,0x81,4,42,struct.pack('<ii',-12,73)),(5,7,0x88,1,0,struct.pack('<II',6,9))]:
        data = struct.pack('<4I2HI',20+len(body),0,parent,oid,kind,rev,label)+body
        db.execute('INSERT INTO nameless VALUES(?,?,?)',(parent,oid,data))
    db.executemany('INSERT INTO comments VALUES(?,?,?,?,?,?)', [
        (0x20068,8,8,0,'MD_42','multi\nline'),(0x20068,7,8,0,'MD_42','other')])
    boxes,links = sheet_text(db.cursor(),1,3,{9})
    assert boxes == [dict(object_id=6,label=42,x=-12,y=73,text='multi\nline')]
    assert links == [dict(source=6,destination=9)]
    with pytest.raises(ValueError,match='crosses'):
        sheet_text(db.cursor(),1,3,{10})
    db.execute("UPDATE comments SET record_type=9 WHERE member_ref=8")
    assert sheet_text(db.cursor(),1,3,{9}) == (boxes,links)
    db.execute("INSERT INTO comments SELECT parent,member_ref,7,rung_content,tag_reference,'conflict' FROM comments WHERE member_ref=8")
    with pytest.raises(ValueError,match='ambiguous'):
        sheet_text(db.cursor(),1,3,{9})
    issues = []
    omitted, _ = sheet_text(db.cursor(), 1, 3, {9}, issues=issues)
    assert omitted[0]['text'] is None and issues == ['Missing or ambiguous drawing text for sheet 3, label 42']
    from acd.l5x.graphic_export import append_notes
    content = []
    assert append_notes(content, {9: 0}, 1, omitted, links) == 2
    assert content == []
    db.close()


def test_graph_note_framing_preserves_each_source_line_break():
    from xml.etree import ElementTree as ET
    from acd.l5x.graphic_export import append_notes
    content = []
    ids = {10: 0}
    assert append_notes(content, ids, 1, [dict(object_id=20, label=1, x=0, y=0,
                        text='Left\r\r\nRight')], [dict(source=20, destination=10)]) == 2
    assert ET.fromstring(content[0]).findtext('Text') == '\nLeft\n\nRight\n'
    assert ET.fromstring(content[1]).attrib == {'FromID': '1', 'ToID': '0'}

def test_chart_note_ids_follow_emitted_chart_nodes(monkeypatch):
    from xml.etree import ElementTree as ET
    from acd.l5x import sfc_graph

    step = dict(kind="Step", object_id=11, label=1, x=0, y=0,
                operand="Start", desc_x=0, desc_y=0, mode=0x12, hide=0)
    box = dict(object_id=15, label=0, x=8, y=4, text="Note")
    sheet = dict(nodes=[step], links=[], boxes=[box],
                 attachments=[dict(source=15, destination=11)], text_issue=None)
    monkeypatch.setattr(sfc_graph, "inspect_chart", lambda *args: [sheet])
    monkeypatch.setattr(sfc_graph, "routine_names", lambda *args: {})
    xml, issue = sfc_graph.chart_xml(None, 1, None, {})
    chart = ET.fromstring(xml)
    assert issue is None
    assert chart.find("TextBox").get("ID") == "1"
    assert chart.find("Attachment").attrib == {"FromID": "1", "ToID": "0"}


@pytest.mark.parametrize("positions,chart_notes,expected", [
    ([(2, 8), (7, 1), (7, 6)], True, [11, 12, 13]),
    ([(2, 8), (7, 1), (7, 6)], False, [13, 12, 11]),
    ([(7, 1), (2, 8), (7, 6)], True, [13, 12, 11]),
    ([(2, 8), (2, 8), (7, 6)], True, [13, 12, 11]),
])
def test_note_numbering_keeps_attachments_with_their_source(positions, chart_notes, expected):
    from xml.etree import ElementTree as ET
    from acd.l5x.graphic_export import append_notes

    boxes = [dict(object_id=11+i, label=3-i, x=x, y=y, text=str(i))
             for i, (x, y) in enumerate(positions)]
    links = [dict(source=b["object_id"], destination=b["object_id"]+10) for b in boxes]
    ids = {21: 0, 22: 1, 23: 2}
    content = []
    append_notes(content, ids, 3, boxes, links, chart_notes=chart_notes)
    nodes = [ET.fromstring(part) for part in content]
    assert [ids[oid] for oid in expected] == [3, 4, 5]
    assert [node.findtext("Text").strip() for node in nodes[:3]] == [str(oid-11) for oid in expected]
    assert [node.attrib for node in nodes[3:]] == [
        {"FromID": str(i), "ToID": str(oid-11)} for i, oid in enumerate(expected, 3)]
