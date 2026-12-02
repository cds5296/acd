import pytest
from xml.etree import ElementTree as ET
from acd.api import ConvertAcdToL5x
from acd.l5x.keying import electronic_keying
from module_fixture import module_acd, module_descriptor


@pytest.mark.parametrize('layout', [None, 'complete-counted'])
@pytest.mark.parametrize(('revision', 'size', 'major', 'expected'), [
    (166, 946, 7, 'ExactMatch'),
    (169, 950, 7, 'ExactMatch'),
    (169, 950, 0x87, 'CompatibleModule'),
])
def test_compatibility_flag_and_reported_revision_are_independent(tmp_path, layout, revision, size, major, expected):
    data = module_descriptor(mask=31) + bytes(size - 946)
    data[8] = major
    acd = module_acd(tmp_path, [data], revision=revision)
    output = tmp_path / 'out.L5X'
    ConvertAcdToL5x(acd, output, rx_attribute_layout=layout).extract()
    module = ET.parse(output).find(".//Module[@Name='TestModule']")
    assert module.get('Major') == '7'
    assert module.find('EKey').get('State') == expected


def test_clear_flag_requires_verified_layout_and_revision():
    data = module_descriptor(mask=31)
    data[8] = 7
    with pytest.raises(ValueError, match='clear compatibility'):
        electronic_keying(data, 169)
    data[8] = 0
    with pytest.raises(ValueError, match='clear compatibility'):
        electronic_keying(data, 166)
