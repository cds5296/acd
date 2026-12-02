import pytest
from acd.l5x.controller_fields import change_mask

@pytest.mark.parametrize('rev,size',[(99,135),(103,136)])
def test_all_mask_bytes_are_read_in_source_endianness(rev,size):
    raw=bytearray(size)
    raw[62:70]=bytes.fromhex('fe dc ba 98 76 54 32 10')
    assert change_mask(0x8e,rev,[raw])=='16#1032_5476_98ba_dcfe'
    assert change_mask(0x8e,rev,[bytes(size)])=='16#0000_0000_0000_0000'
    assert change_mask(0x8e,rev,[raw,raw]) is None
    assert change_mask(0x8e,rev,[raw[:-1]]) is None
    assert change_mask(0x69,rev,[raw]) is None
    assert change_mask(0x8e,100,[raw]) is None
