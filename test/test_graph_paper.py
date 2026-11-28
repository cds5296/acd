import struct
from types import SimpleNamespace

from acd.l5x.graph_paper import paper_record, resolve_fields


def property_record(code=5):
    field = 'SHEETSIZE\0'.encode('utf-16-le')
    payload = struct.pack('<HHIII', 0x6d, 77, 0, 0xdd6220b4, 0x2400)
    tail = bytes([0xc4]) + bytes(13) + struct.pack('<I', code)
    part = struct.pack('<HHHI', 0, 10, len(tail), 0x20068) + payload + field + tail
    raw = struct.pack('<I', len(part)) + part
    return SimpleNamespace(identifier=0xfafa, len_record=len(raw)+6,
                           record=SimpleNamespace(record_buffer=raw))


def test_typed_setting_is_owned_and_unverified_lengths_or_codes_are_omitted():
    rec = property_record()
    assert paper_record(rec) == ((0x20068, 77), 'SheetSize', 'C - 17 x 22 in')
    assert paper_record(property_record(17))[-1] is None
    rec.record.record_buffer = rec.record.record_buffer[:-1]
    assert paper_record(rec)[-1] is None


def test_duplicate_sizes_do_not_conflict_with_an_independent_orientation():
    settings = [('SheetSize', 'B - 11 x 17 in'), ('SheetSize', 'C - 17 x 22 in'),
                ('SheetOrientation', 'Landscape')]
    assert resolve_fields(settings) == resolve_fields(settings[::-1]) == (
        {'SheetOrientation': 'Landscape'}, ['SheetSize'])
