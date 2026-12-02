import struct
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import pytest

from acd.api import ConvertAcdToL5x
from acd.l5x.profile_catalog import profile_catalog_number
from module_fixture import module_acd, module_descriptor


def resolve(children, port='EN', identity=(0xabc, 0x0c, 1), revision=(1, 2)):
    profile = SimpleNamespace(properties=children, ports={1: SimpleNamespace(kind=port)})
    return profile_catalog_number(profile, identity, *revision)


def test_eds_named_and_explicitly_empty_catalog():
    eds = '<PL>01<Version Name="1.3"/></PL><Vendor>Example</Vendor>'
    assert resolve(eds + '<CatNum>Example-1</CatNum>') == 'Example-1'
    assert resolve(eds + '<CatNum/>') == '0ABC_000C_0001'
    assert resolve(eds) is None
    assert resolve(eds + '<CatNum/><CatNum/>') is None
    assert resolve(eds + '<CatNum/>', port='PointIO') is None
    assert resolve('<CatNum/>') is None


def test_point_guard_series_requires_named_product_and_known_revision():
    for model in ('1734-IB8S', '1734-OB8S'):
        element = '<CatNum>' + model + '</CatNum>'
        assert resolve(element, 'PointIO', (1, 35, 123), (2, 1)) == model + '/B'
        assert resolve(element, 'PointIO', (1, 35, 123), (3, 1)) is None
        assert resolve(element, 'EN', (1, 35, 123), (2, 1)) is None


def test_documented_port_and_revision_select_the_adapter_series():
    adapter = '<CatNum>1734-AENTR</CatNum>'
    for revision, expected in [((5, 1), 'B'), ((5, 15), 'B'), ((6, 12), 'C')]:
        assert resolve(adapter, 'PointIO', (1, 12, 1), revision) == '1734-AENTR/' + expected
    assert resolve(adapter, 'PointIO', (1, 12, 1), (6, 1)) is None
    assert resolve(adapter, 'PointIO', (2, 12, 1), (5, 1)) is None


def test_point_discrete_catalog_requires_the_matching_model_identity_and_revision():
    for model, code in [('1734-IB8', 216), ('1734-OB8', 232)]:
        field = f'<CatNum>{model}</CatNum>'
        assert resolve(field, 'PointIO', (1, 7, code), (3, 1)) == model + '/C'
        assert resolve(field, 'PointIO', (1, 7, code + 1), (3, 1)) is None
        assert resolve(field, 'PointIO', (1, 7, code), (4, 1)) is None


@pytest.mark.parametrize('layout', [None, 'complete-counted'])
def test_eds_catalog_round_trips_through_module_xml(tmp_path, layout):
    identity = (1234, 12, 345)
    descriptor = module_descriptor()
    struct.pack_into('<HHH', descriptor, 2, *identity)
    instance = 0x1234
    struct.pack_into('<I', descriptor, 36, instance)
    profile = (b'<in><Port Id="1" Type="EN"/></in><public>'
               b'<PL>01<Version/></PL><Vendor>Example</Vendor>'
               b'<CatNum>R&amp;D "A" &lt;B&gt;</CatNum></public>')
    source = module_acd(tmp_path, [descriptor], profile=(instance, profile))
    for catalog, expected in [(None, 'R&D "A" <B>'), ({identity: 'A&B "C"'}, 'A&B "C"')]:
        output = tmp_path / 'preview.L5X'
        with pytest.warns(RuntimeWarning, match='Incomplete'):
            ConvertAcdToL5x(source, output, catalog_file=catalog, rx_attribute_layout=layout).extract()
        module = ET.parse(output).find("./Controller/Modules/Module[@Name='TestModule']")
        assert module.attrib['CatalogNumber'] == expected
