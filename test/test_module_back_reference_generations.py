import sqlite3
import struct

import pytest

from acd.l5x.module_references import resolve
from test_module_references import raw


@pytest.mark.parametrize(('revision','size','valid'), [(169, 950, True), (174, 1504, True),
                                                       (169, 949, False), (175, 1504, False)])
def test_only_verified_revision_and_descriptor_extent_supply_a_back_link(revision, size, valid):
    body = bytearray(raw(0x69))
    struct.pack_into('<H', body, 8, revision)
    body.extend(struct.pack('<II', 1, size) + bytes(size))
    body.extend(struct.pack('<III', 0x140, 4, 4) + struct.pack('<II', 2, 0))
    struct.pack_into('<II', body, 74, len(body) - 74, 3)
    with sqlite3.connect(':memory:') as db:
        cur = db.cursor()
        cur.execute('CREATE TABLE comps(object_id,parent_id,comp_name,record)')
        cur.executemany('INSERT INTO comps VALUES(?,?,?,?)', [
            (1, 0, 'Controller', b''), (2, 1, 'RxTagCollection', b''),
            (3, 1, 'RxMapDeviceCollection', b''), (4, 2, 'Display', raw(0x6b, 0x1069)),
            (5, 3, 'Module', body)])
        names = {4: 'Display'}
        issues = resolve(cur, names)
        assert names.get(4) == ('Module' if valid else None)
        assert (4 in issues) != valid
