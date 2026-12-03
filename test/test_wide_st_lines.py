import struct

import pytest

from acd.l5x.st_decoder import _decode_line_text


def test_extended_count_preserves_surrogates_and_trailing_whitespace():
    text = 'x' * 260 + '🙂  '
    raw = text.encode('utf-16-le')
    prefix = bytes.fromhex('ff fe ff ff') + struct.pack('<H', len(raw) // 2)
    assert _decode_line_text(prefix + raw) == text
    for malformed in (prefix + raw[:-2], prefix + raw + bytes(2), prefix[:4] + b'\xff\xff' + raw):
        with pytest.raises(ValueError):
            _decode_line_text(malformed)
