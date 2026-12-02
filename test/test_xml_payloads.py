import xml.etree.ElementTree as ET
import pytest
from acd.l5x.elements import LocalTag, _escape_xml_attr


def test_description_preserves_delimiter_blank_lines_and_carriage_return():
    text = 'first\n\nsecond ]]> tail\rfinal'
    tag = LocalTag('Item', 'Item', 'DINT', None, 'Decimal', 'Read/Write', text)
    description = ET.fromstring(tag.to_xml()).find('Description')
    assert description.text == '\n' + text + '\n'


@pytest.mark.parametrize('text', ['a\x01b', '\ud800'])
def test_illegal_characters_are_rejected_not_removed(text):
    with pytest.warns(RuntimeWarning, match="omitted"):
        _escape_xml_attr(text)
    tag = LocalTag('Item', 'Item', 'DINT', None, 'Decimal', 'Read/Write', text)
    with pytest.raises(ValueError):
        tag.to_xml()
