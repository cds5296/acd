import struct

import pytest
from acd.l5x.connection_fields import measured_network_delay


@pytest.mark.parametrize('size', [793, 797])
@pytest.mark.parametrize('kind,ticks,expected', [
    (28, 137, '17.536'), (29, 135, '17.280'), (30, 0, '0'),
    (30, 0x101, None), (5, 137, None),
])
def test_measured_delay_is_bounded_and_specific_to_safety(size, kind, ticks, expected):
    buf = bytearray(size)
    struct.pack_into('<H', buf, 0, kind)
    struct.pack_into('<H', buf, 314, ticks)
    assert measured_network_delay(buf) == expected
    assert measured_network_delay(buf[:315]) is None
