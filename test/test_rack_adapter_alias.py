import sqlite3
import struct
from types import SimpleNamespace

import pytest

from acd.l5x.rack_annotations import adapter_alias
from acd.record.attribute_bounds import attribute_layout


@pytest.mark.parametrize('change', ['valid', 'other parent', 'duplicate slot', 'wrong role',
                                     'other scope', 'wrong symbol', 'wrong index', 'truncated',
                                     'compat tail', 'counted truncation', 'false length', 'null backing'])
def test_rack_alias_requires_independent_ownership(change):
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE comps(object_id, parent_id, comp_name, record_type)')
    db.executemany('INSERT INTO comps VALUES(?,?,?,?)',
                   [(3, 7, 'RxTagCollection', 256), (11, 3, None if change == 'null backing' else '&00000005:I', 1280)])
    text = ('@0000000b@.@0000000c@[' + ('2' if change == 'wrong index' else '3') + ']\0').encode('utf-16-le')
    record = bytearray(688)
    struct.pack_into('<II', record, 74, len(record) + len(text) - 78 + int(change == 'false length'), 2)
    struct.pack_into('<II', record, 82, 1, 590)
    struct.pack_into('<II', record, 680, 0x65, len(text))
    omitted = 8 if change == 'truncated' else 4 if change in ('compat tail', 'counted truncation') else 0
    record += text[:len(text) - omitted]
    module = SimpleNamespace(_record_oid=9, _slot=3, _physical_profile=SimpleNamespace(
        ports={1: SimpleNamespace(kind='PointIO', address='3')}))
    with attribute_layout('complete-counted' if change == 'counted truncation' else 'compat'):
        result = adapter_alias(record, '&00000005:4:I' if change == 'wrong symbol' else '&00000005:3:I',
                               module, 'OutAliasTag' if change == 'wrong role' else 'InAliasTag',
                               [6] if change == 'other parent' else [5],
                               [9, 10] if change == 'duplicate slot' else [9],
                               8 if change == 'other scope' else 7, db.cursor())
    assert result == (change in ('valid', 'compat tail'))
    db.close()
