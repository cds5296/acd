import sqlite3
from types import SimpleNamespace as N
import pytest
from acd.l5x import message_fields


def test_member_identity_must_belong_to_the_referenced_tag_type(monkeypatch):
    db=sqlite3.connect(':memory:')
    db.execute('CREATE TABLE comps(object_id,parent_id,comp_name,record_type,record)')
    db.executemany('INSERT INTO comps VALUES(?,?,?,?,?)', [
        (2,1,'RxTagCollection',256,b''),(3,2,'Source',256,b't'),(4,17,'RxTypeMemberCollection',256,b''),
        (5,4,'Part',256,b''),(6,18,'RxTypeMemberCollection',256,b''),(7,6,'Wrong',256,b'')])
    monkeypatch.setattr(message_fields.RxGeneric,'from_bytes',lambda _:N(main_record=N(data_type=17)))
    def decode(text):
        return message_fields.operand(db.cursor(),1,(text+chr(0)).encode('utf-16-le'))
    assert decode('@00000003@.@00000005@[12]')=='Source.Part[12]'
    with pytest.raises(ValueError,match='tag type'):
        decode('@00000003@.@00000007@')
    db.close()
