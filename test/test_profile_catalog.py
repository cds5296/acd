from types import SimpleNamespace
from acd.l5x.profile_catalog import profile_catalog_number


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
