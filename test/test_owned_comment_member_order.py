import sqlite3
from types import SimpleNamespace

from acd.l5x import annotations


def test_overlay_comment_order_requires_a_complete_unique_member_layout(monkeypatch):
    monkeypatch.setattr(annotations.RxGeneric, 'from_bytes', lambda raw:
                        SimpleNamespace(comment_id=3, record_buffer=b'xx' + raw))
    with sqlite3.connect(':memory:') as db:
        cur = db.cursor()
        cur.execute('CREATE TABLE comps(object_id,parent_id,comp_name,record_type,seq_number,record)')
        cur.executemany('INSERT INTO comps VALUES(?,?,?,?,?,?)', [
            (1, 0, 'RxDataTypeCollection', 256, 0, b''),
            (2, 1, 'Item', 256, 0, b'00'),
            (3, 2, 'RxTypeMemberCollection', 256, 0, b''),
            (4, 3, 'Word', 256, 0, b'\x01\0'),
            (5, 3, 'FirstBit', 256, 1, b'\x02\0'),
            (6, 3, 'SecondBit', 256, 2, b'\x03\0')])
        members = [SimpleNamespace(name=name, offset=offset, bit=bit) for name, offset, bit in
                   [('Word', 8, None), ('FirstBit', 0, 7), ('SecondBit', 0, 1)]]
        layout = SimpleNamespace(size=12, members=members)
        def names():
            resolved = annotations.member_map(cur, {'ITEM': layout})
            return [v[0] for v in sorted(resolved.values(), key=lambda v: v[1])]
        assert names() == ['FIRSTBIT', 'SECONDBIT', 'WORD']
        layout.members = members[:-1]
        assert names() == ['WORD', 'FIRSTBIT', 'SECONDBIT']
        layout.members = members
        cur.execute('INSERT INTO comps VALUES(7,1,"Item",256,1,?)', (b'00',))
        assert names() == ['WORD', 'FIRSTBIT', 'SECONDBIT']

def test_equal_numeric_bit_and_array_positions_keep_their_distinct_paths():
    paths = ['[3].FIELD[0]', '[3].FIELD.0', '[3].FIELD[1]']
    expected = ['[3].FIELD.0', '[3].FIELD[0]', '[3].FIELD[1]']
    for sequence in (paths, paths[::-1]):
        assert sorted(sequence, key=lambda ref: annotations.sort_key(ref, ref, {})) == expected
