import sqlite3
import struct
from xml.etree import ElementTree as ET
import pytest
from acd.l5x.module_config import integer_config, config_size, target


def test_signed_config_words_use_verified_extent_and_separate_config_size():
    fields={0x64:struct.pack('<IIII',4,0,0,1),0x65:bytes.fromhex('c420'),
            0x66:struct.pack('<iiii',10,-67,0,85)}
    x=ET.fromstring(integer_config(fields))
    assert x.get('ConfigSize')=='6'
    assert x.findtext('Data')=='[10,-67,0,85]'
    for key,bad in [(0x64,struct.pack('<IIII',5,0,0,1)),(0x65,b'x'),(0x66,b'x')]:
        with pytest.raises(ValueError):
            integer_config({**fields,key:bad})


@pytest.mark.parametrize('data',[b'abc',bytes(12),struct.pack('<II',12,0)])
def test_invalid_size_is_never_inferred_from_padding(data):
    with pytest.raises(ValueError):
        config_size(data)


def test_only_live_targets_in_same_controller_are_accepted():
    db=sqlite3.connect(':memory:')
    db.execute('CREATE TABLE comps(object_id,parent_id,record_type,comp_name,record)')
    db.executemany('INSERT INTO comps VALUES(?,?,?,?,?)',[
        (2,1,256,'RxDataCollection',b''),(3,2,256,'A',b'value'),(4,2,512,'B',b'old')])
    assert target(db.cursor(),1,3)==('RxDataCollection',b'value')
    for root,oid in [(9,3),(1,4)]:
        with pytest.raises(ValueError):
            target(db.cursor(),root,oid)
    db.close()


def test_partial_config_header_retains_size_without_inventing_missing_words():
    prefix = struct.pack('<ii', 8, 7)
    assert config_size(prefix, 12) == 4
    assert config_size(struct.pack('<I', 4), 8) == 0
    with pytest.raises(ValueError):
        config_size(prefix, 11)
    with pytest.raises(ValueError):
        config_size(prefix[:3], 12)
