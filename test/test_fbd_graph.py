import sqlite3
import struct
import pytest
from acd.l5x.fbd_graph import sheet_geometry


def rec(parent,oid,kind,rev,payload=b''):
    return struct.pack('<IIIIHHI',20+len(payload),0,parent,oid,kind,rev,0)+payload


def setup(endpoint=2):
    db=sqlite3.connect(':memory:')
    db.execute('CREATE TABLE nameless(object_id,parent_id,record)')
    for oid,parent,kind,rev,body in [(10,1,7,0,b''),(11,1,9,1,b''),
        (2,10,0xe,1,struct.pack('<ii',-10,20)),(3,10,0xd,1,struct.pack('<ii',80,-5)),
        (4,11,0x11,7,struct.pack('<IIII',endpoint,3,3,6))]:
        db.execute('INSERT INTO nameless VALUES(?,?,?)',(oid,parent,rec(parent,oid,kind,rev,body)))
    sheet = bytearray(48)
    struct.pack_into('<I',sheet,40,2)
    return db,sheet


def test_graph_preserves_sheet_coordinates_and_directed_pin_ids():
    db,s=setup()
    item=sheet_geometry(db.cursor(),1,s)
    assert item['number']==2
    assert item['nodes'][0]==dict(object_id=2,kind='IRef',x=-10,y=20,label=0)
    assert item['wires']==[dict(source=2,source_pin=3,destination=3,destination_pin=6)]
    db.close()


def test_graph_rejects_foreign_endpoint_and_truncated_record():
    db,s=setup(7)
    with pytest.raises(ValueError,match='outside'):
        sheet_geometry(db.cursor(),1,s)
    db.execute("UPDATE nameless SET record=X'00' WHERE object_id=4")
    with pytest.raises(ValueError,match='identity'):
        sheet_geometry(db.cursor(),1,s)
    db.close()
