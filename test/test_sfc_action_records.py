import struct
from types import SimpleNamespace

import pytest
from acd.l5x import sfc_graph


def test_action_body_is_selected_by_pointer_and_parent(monkeypatch):
    step = bytearray(84)
    struct.pack_into('<I', step, 56, 10)
    collection = bytes(24) + struct.pack('<HI', 1, 11)
    body = bytearray(72)
    struct.pack_into('<I', body, 32, 3)
    struct.pack_into('<II', body, 40, 21, 22)
    node = bytearray(52)
    struct.pack_into('<I', node, 36, 31)
    def children(cur, owner):
        return {10:[(11, 0x3ed, 1, body)], 11:[(21, 0x7d3, 9, bytes(52)), (22, 0x7d3, 9, node)]}[owner]
    def level(cur, owners, kind, ver, size):
        return {(7,0x3ec):[(10,collection)], (22,0x7d2):[(31, b'')]}[(owners[0],kind)]
    monkeypatch.setattr(sfc_graph, 'level', level)
    monkeypatch.setattr(sfc_graph, 'children', children)
    monkeypatch.setattr(sfc_graph, 'node_fields', lambda *args: {'operand':'ActionTag'})
    def decode(parent, index):
        assert (parent,index) == (22,31)
        return [(0,'X := 1;'), (1,'')]
    decoder = SimpleNamespace(decode_condition_index=decode)
    got = sfc_graph.step_action(None, 1, 7, step, decoder)
    assert got['qualifier'] == 'Stored' and got['lines']==[(0,'X := 1;'),(1,'')]
    struct.pack_into('<I',body,44,23)
    with pytest.raises(ValueError,match='owned record'):
        sfc_graph.step_action(None, 1, 7, step, decoder)
