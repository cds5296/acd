import pytest
from acd.l5x.sfc_names import naming_fields


def test_optional_names_require_a_terminator_in_each_slot():
    slots = bytearray(324)
    slots[82:86] = 'Tr'.encode('utf-16-le')
    assert naming_fields(slots) == {'TransitionName':'Tr'}
    slots[246:] = b'x' * 78
    with pytest.raises(ValueError, match='Unterminated'):
        naming_fields(slots)
