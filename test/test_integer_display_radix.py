import pytest
from xml.etree import ElementTree as ET

from acd.api import ConvertAcdToL5x
from acd.l5x.numeric_values import numeric_xml
from test_bounded_dint_array import array_project


@pytest.mark.parametrize('layout', [None, 'complete-counted'])
@pytest.mark.parametrize('code,radix,number,display', [
    (2, 'Binary', -2, '2#1111_1111_1111_1111_1111_1111_1111_1110'),
    (5, 'Hex', 0x000A1B2C, '16#000a_1b2c'),
    (3, 'Octal', 0, '8#00_000_000_000'),
])
def test_scalar_display_is_independent_of_l5k(tmp_path, layout, code, radix, number, display):
    acd = array_project(tmp_path, number, 0, b'', scalar=True, radix=code)
    dest = tmp_path / 'preview.L5X'
    ConvertAcdToL5x(acd, dest, rx_attribute_layout=layout).extract()
    tag = ET.parse(dest).find(".//Controller/Tags/Tag[@Name='SampleArray']")
    assert tag.findtext("Data[@Format='L5K']").strip() == str(number)
    assert tag.find("Data[@Format='Decorated']/DataValue").attrib == {
        'DataType': 'DINT', 'Radix': radix, 'Value': display}


def test_int_uses_its_own_width():
    result = ET.fromstring('<Tag>' + numeric_xml('INT', None, b'\x00\x80', display_radix='Hex') + '</Tag>')
    assert result.find("Data[@Format='Decorated']/DataValue").get('Value') == '16#8000'
