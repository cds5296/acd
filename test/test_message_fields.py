import struct
import sqlite3
from types import SimpleNamespace

import pytest
from acd.l5x.message_fields import parameter_fields, inspect_message
from acd.record.attribute_bounds import attribute_layout


def descriptor(size=354, version=7):
    raw = bytearray(82)
    struct.pack_into('<HH', raw, 8, version, 0x8d)
    body = bytearray(size)
    if size == 354:
        struct.pack_into('<HH', body, 139, 12, 60)
        struct.pack_into('<HHIH', body, 330, 0x4c, 0x342, 0x120450, 3)
    raw.extend(struct.pack('<II', 1, size) + body)
    raw.extend(struct.pack('<IIH', 0x66, 2, 0x4c))
    struct.pack_into('<II', raw, 74, len(raw)-74, 2)
    return bytes(raw)


def test_scoped_link_and_bounded_parameter_fields():
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE comps(object_id,parent_id,comp_name,record_type,record)')
    db.executemany('INSERT INTO comps VALUES(?,?,?,?,?)', [
        (2,1,'RxTagCollection',256,b''), (3,1,'RxMsgCollection',256,b''),
        (4,2,'Tag',256,b''), (5,3,'Descriptor',256,descriptor())])
    tag = SimpleNamespace(_source_oid=4,_data_table_instance=5)
    with attribute_layout('complete-counted'):
        evidence = inspect_message(db.cursor(),tag)
        assert evidence['verified_fields'] == dict(RequestedLength='12',ServiceCode='16#004c',
            ObjectType='16#0342',TargetObject='1180752',AttributeNumber='16#0003')
        db.execute('UPDATE comps SET parent_id=99 WHERE object_id=3')
        with pytest.raises(ValueError,match='scoped'):
            inspect_message(db.cursor(),tag)
    db.close()


@pytest.mark.parametrize('size,version',[(353,7),(354,8)])
def test_unknown_message_layout_is_not_interpreted(size,version):
    with attribute_layout('complete-counted'), pytest.raises(ValueError):
        parameter_fields(descriptor(size,version))
