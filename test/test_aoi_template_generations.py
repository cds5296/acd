import sqlite3
import struct

import pytest
from acd.l5x.aoi_defaults import templates
from acd.record.attribute_bounds import attribute_layout
from test_fixed_array_alias import declaration


@pytest.mark.parametrize('type_version,data_version', [(171, 36), (177, 38)])
def test_template_value_requires_the_scoped_type_and_dti_pair(type_version, data_version):
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE comps(object_id,parent_id,comp_name,record_type,record)')
    tag = declaration(11, 2, 'Template', [], dimension=0, cip_type=0, reference=13, displacement=0)
    struct.pack_into('<I', tag, 42, 12)
    def rx(revision, cip, instance, fields):
        data = bytearray(82)
        struct.pack_into('<HHH', data, 8, revision, cip, instance)
        for key, value in fields:
            data.extend(struct.pack('<II', key, len(value)) + value)
        struct.pack_into('<II', data, 74, len(data)-74, len(fields))
        return bytes(data)
    name = '__DEFVAL_00000007'
    db.executemany('INSERT INTO comps VALUES(?,?,?,?,?)', [
        (2, 1, 'RxTagCollection', 0, b''), (3, 1, 'RxDataTypeCollection', 0, b''),
        (4, 1, 'RxDataCollection', 0, b''), (11, 2, name, 264, bytes(tag)),
        (12, 3, 'Instruction', 256, rx(type_version, 0x6c, 7, [])),
        (13, 4, 'Data', 256, rx(data_version, 0x6a, 9, [(102, b'abcd')]))])
    with attribute_layout('complete-counted'):
        assert templates(db.cursor(), 1, {}, None)['Instruction'] == [(11, 264, b'abcd')]
        db.execute('UPDATE comps SET parent_id=99 WHERE object_id=13')
        assert templates(db.cursor(), 1, {}, None)['Instruction'] == [(11, 264, None)]
    db.close()
