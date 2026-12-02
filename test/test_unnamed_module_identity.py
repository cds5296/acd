import struct
from xml.etree import ElementTree as ET

import pytest
from acd.api import ConvertAcdToL5x
from module_fixture import module_acd, module_descriptor


@pytest.mark.parametrize('mode', [None, 'complete-counted'])
@pytest.mark.parametrize('kind,expected', [(7, (7, 216)), (123, (0, 28))])
def test_unnamed_module_identity_follows_product_type(tmp_path, mode, kind, expected):
    desc = module_descriptor()
    struct.pack_into('<HH', desc, 4, kind, 216)
    archive = module_acd(tmp_path, [desc], name='$ab12cd34$')
    out = tmp_path/'preview.L5X'
    ConvertAcdToL5x(archive, out, rx_attribute_layout=mode).extract()
    module, = [m for m in ET.parse(out).findall('.//Module') if 'Name' not in m.attrib]
    assert (int(module.get('ProductType')), int(module.get('ProductCode'))) == expected
