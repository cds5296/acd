import struct
from xml.etree import ElementTree as ET

import pytest

from acd.api import ConvertAcdToL5x
from module_fixture import module_acd, module_descriptor


def export_ports(tmp_path, mode, xml, *, ref=0xcabc, profile_revision=38, identity=(1, 14, 108),
                 terminal=True):
    value = module_descriptor(slot=77) + bytearray(1504 - 946)
    struct.pack_into('<HHHBB', value, 2, *identity, 34, 11)
    struct.pack_into('<I', value, 36, ref)
    source = module_acd(tmp_path, [value], revision=173, final_padding=not terminal,
                        profile=(0xcabc, xml), profile_revision=profile_revision,
                        excluded_word=True)
    out = tmp_path / 'preview.L5X'
    with pytest.warns(RuntimeWarning, match='Incomplete'):
        result = ConvertAcdToL5x(source, out, rx_attribute_layout=mode).extract()
    module = ET.parse(out).find(".//Module[@Name='TestModule']")
    assert module is not None and module.get('ParentModule') == 'Local'
    return module.findall('Ports/Port'), [i for i in result.diagnostics
                                         if i.get('owner') == 'TestModule']


@pytest.mark.parametrize('mode', ['compat', 'complete-counted'])
@pytest.mark.parametrize('kind,address', [('ICP', '0'), ('Compact', '8')])
def test_port_identity_and_slot_come_from_the_owned_input_section(tmp_path, mode, kind, address):
    xml = (f'<in><Port Id="3" Type="{kind}" Addr="{address}" Ups="False"/>'
           '<Port Id="4" Type="Other" Addr="rack:A" Ups="False"/></in>'
           '<private><Port Id="3" Type="ICP" Addr="78"/></private>').encode()
    ports, issues = export_ports(tmp_path, mode, xml)
    assert [p.attrib for p in ports] == [
        {'Id': '3', 'Type': kind, 'Address': address, 'Upstream': 'false'}]
    assert not any(i['code'] == 'module-profile' for i in issues)


@pytest.mark.parametrize('mode', ['compat', 'complete-counted'])
def test_absent_profile_address_is_not_filled_from_the_descriptor(tmp_path, mode):
    ports, _ = export_ports(tmp_path, mode, b'<in><Port Id="1" Type="ICP" Ups="False"/></in>')
    assert len(ports) == 1 and 'Address' not in ports[0].attrib


@pytest.mark.parametrize('case', ['wrong-owner', 'wrong-revision', 'duplicate', 'unfinished'])
def test_invalid_profile_cannot_supply_a_slot(tmp_path, case):
    port = b'<Port Id="1" Type="ICP" Addr="5" Ups="False"/>'
    xml = b'<in>' + (port * 2 if case == 'duplicate' else port) + b'</in>'
    ports, issues = export_ports(tmp_path, 'compat', xml[:-2] if case == 'unfinished' else xml,
                                 ref=0xcabb if case == 'wrong-owner' else 0xcabc,
                                 profile_revision=36 if case == 'wrong-revision' else 38)
    assert not ports
    assert any(i['code'] == 'module-profile' for i in issues)


@pytest.mark.parametrize('mode', ['compat', 'complete-counted'])
def test_chassis_port_replaces_its_own_id_and_preserves_an_ethernet_sibling(tmp_path, mode):
    xml = b'<in><Port Id="1" Type="ICP" Addr="3" Ups="False"><Bus Size="6"/></Port></in>'
    ports, _ = export_ports(tmp_path, mode, xml, identity=(1, 12, 166))
    assert [(p.get('Id'), p.get('Type')) for p in ports] == [('1', 'ICP'), ('2', 'Ethernet')]
    assert ports[0].get('Address') == '3'
    assert ports[0].find('Bus').get('Size') == '6'


@pytest.mark.parametrize('mode', ['compat', 'complete-counted'])
def test_leading_descriptor_stays_on_its_existing_port_path(tmp_path, mode):
    xml = b'<in><Port Id="1" Type="Compact" Addr="7" Ups="False"/></in>'
    ports, issues = export_ports(tmp_path, mode, xml, profile_revision=36, terminal=False)
    assert not ports
    assert not any(i['code'] == 'module-profile' for i in issues)
