import struct
from types import SimpleNamespace

import pytest

from acd.l5x.annotations import operand
from acd.record.comments import CommentsRecord


def row(kind, parent, ref, text, selector=0x100):
    header = struct.pack('<HHHI', 0, kind, 7, parent)
    prefix = struct.pack('<4I', 0, 0, 1, selector)
    data = header + prefix + ref.encode('utf-16-le') + bytes(2) + text
    return SimpleNamespace(identifier=0xfafa, record=SimpleNamespace(
        record_buffer=struct.pack('<I', len(data)) + data))


@pytest.mark.parametrize('kind', [18, 20, 21, 22, 24, 28, 29])
def test_indexed_member_owner_and_property(kind):
    parent = (10 << 16) | 0x6b
    ref = '[12].!00000304[5].2'
    rec = row(kind, parent, ref, b'same text\x00')
    result = CommentsRecord.parse(rec)
    assert result[3:7] == ('same text', kind, parent, ref)
    assert CommentsRecord.member_property(rec, result) == 0x100
    assert operand(result[6], {0x304: ('FIELD', 0)}) == '[12].FIELD[5].2'
    assert operand(result[6], {}) is None
    other = row(kind, parent, ref, b'same text\x00', 0x777)
    assert CommentsRecord.member_property(other, CommentsRecord.parse(other)) == 0x777


def test_foreign_owner_and_missing_text_terminator():
    assert CommentsRecord.parse(row(18, 0x69, '[1].!00000304', b'text\x00')) is None
    assert CommentsRecord.parse(row(18, 0x6b, '[1].!00000304', b'broken')) is None
