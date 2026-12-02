import struct

import pytest

from acd.l5x.aoi_contract import prescan_setting


@pytest.mark.parametrize(('word', 'absent', 'expected'), [
    (0, None, None),
    (0, 'false', 'false'),
    (1, None, 'true'),
    (1, 'false', None),
    (None, None, None),
    (None, 'false', 'false'),
])
def test_prescan_record_requires_consistent_owner_evidence(word, absent, expected):
    attributes = {} if word is None else {0x194: struct.pack('<I', word)}
    assert prescan_setting(attributes, absent) == expected


def test_malformed_prescan_word_stays_unreadable():
    with pytest.raises(ValueError, match='Unsupported AOI execution word'):
        prescan_setting({0x194: b'\x00'}, 'false')
