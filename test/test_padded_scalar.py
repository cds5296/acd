import struct
from xml.etree import ElementTree as ET

import pytest
from acd.api import ConvertAcdToL5x
from test_bounded_dint_array import array_project


@pytest.mark.parametrize('mode,owner,padding,expected', [
    (None, True, b'\xff' * 16, None),
    ('complete-counted', True, b'\xff' * 16, '-731'),
    ('complete-counted', False, b'\xff' * 16, None),
    ('complete-counted', True, b'\xff' * 15 + b'\x01', None),
])
def test_padded_scalar_export_requires_explicit_contract_and_owner(tmp_path, mode, owner, padding, expected):
    source = array_project(tmp_path, -731, 4, struct.pack('<i', -731) + padding, scalar=True, owner=owner)
    out = tmp_path/'preview.L5X'
    ConvertAcdToL5x(source, out, rx_attribute_layout=mode).extract()
    tag = ET.parse(out).find("./Controller/Tags/Tag[@Name='SampleArray']")
    value = tag.find("Data[@Format='Decorated']/DataValue")
    assert (value.get('Value') if value is not None else None) == expected
    literal = tag.findtext("Data[@Format='L5K']")
    assert (literal.strip() if literal is not None else None) == expected
