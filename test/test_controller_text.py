import pytest
from acd.l5x.controller_fields import bounded_text


def test_optional_terminator_bom_and_non_bmp_code_point_are_preserved():
    for text in ['MostRecent','\ufeffMostRecent\0','X\U0001f600']:
        assert bounded_text([text.encode('utf-16-le')])==text.lstrip('\ufeff').rstrip('\0')
    assert bounded_text([]) is None


@pytest.mark.parametrize('fields',[[b'x'],[b'\x00\xd8'],[b''],[bytes(2),bytes(2)],['A\0B'.encode('utf-16-le')]])
def test_empty_malformed_or_conflicting_controller_values(fields):
    if fields==[b'']:
        assert bounded_text(fields) is None
    else:
        with pytest.raises(ValueError):
            bounded_text(fields)
