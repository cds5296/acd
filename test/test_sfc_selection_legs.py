import sqlite3
import struct

import pytest

from acd.l5x.sfc_graph import selection_branch


def record(parent, oid, kind, rev, label, data):
    return struct.pack('<4I2HI', 20 + len(data), 0, parent, oid, kind, rev, label) + data


@pytest.mark.parametrize('diverge', [False, True])
def test_leg_ids_follow_the_owned_list_and_require_the_right_leg_class(diverge):
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE nameless(parent_id,object_id,record)')
    kind = 0x3f9 if diverge else 0x3fa
    body = struct.pack('<3I', 0, 128, 2) + (struct.pack('<I', 1) if diverge else b'')
    raw = record(0, 1, kind, 1, 8, body)
    db.execute('INSERT INTO nameless VALUES(?,?,?)',
               (1, 2, record(1, 2, 0x3f4, 0, 0xffffffff, struct.pack('<HII', 2, 4, 3))))
    leaf = 0x3f5 if diverge else 0x3f6
    for oid in (3, 4):
        db.execute('INSERT INTO nameless VALUES(?,?,?)', (2, oid, record(2, oid, leaf, 1, oid, bytes(8))))
    branch = selection_branch(db.cursor(), 1, kind, raw)
    assert (branch['legs'], branch['diverge'], branch['y']) == ((4, 3), diverge, 128)
    db.execute('UPDATE nameless SET record=? WHERE object_id=4', (record(2, 4, leaf, 2, 4, bytes(8)),))
    with pytest.raises(ValueError, match='leg'):
        selection_branch(db.cursor(), 1, kind, raw)
    db.close()
