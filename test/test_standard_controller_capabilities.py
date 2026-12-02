from pathlib import Path
from types import SimpleNamespace as N
from xml.etree import ElementTree as ET

import pytest

from acd.api import ConvertAcdToL5x
from acd.l5x.controller_fields import apply_standard_5580_capabilities


@pytest.mark.parametrize('stem', ['ACDTestsWithAOI', 'ACDTestsEmptyRedundant'])
def test_standard_5580_classes_and_integrated_port_match_native(tmp_path, stem):
    source = Path(__file__).resolve().parents[1] / 'resources' / stem
    output = tmp_path / 'project.L5X'
    ConvertAcdToL5x(source.with_suffix('.ACD'), output).extract()
    native = ET.parse(source.with_suffix('.L5X')).find('Controller')
    actual = ET.parse(output).find('Controller')
    for path in ('Programs/Program', 'Tasks/Task'):
        select = lambda owner: [(node.get('Name'), node.get('Class')) for node in owner.findall(path)]
        assert select(actual) == select(native)
    get_ports = lambda owner: [a.attrib for a in owner.findall('EthernetPorts/EthernetPort')]
    assert get_ports(actual) == get_ports(native)
    assert (actual.find('EthernetPorts') is None) == (native.find('EthernetPorts') is None)
    assert actual.find("Modules/Module/Ports/Port[@Type='Ethernet']") is not None


def test_conflicting_and_nonmatching_identities_preserve_class_evidence():
    quick = ET.fromstring('<Q Name="C"><DeviceIdentity VendorID="1" ProductType="14" ProductCode="168" '
                         'MajorRevision="34" MinorRevision="11"/></Q>')
    root = N(name='CPU', parent_module='CPU', vendor=1, product_type=14, product_code=168, major=34, minor=11)
    controller = N(name='C', modules=[root], programs=[N(cls='Standard')], tasks=[N(cls='Safety')],
                   _metadata_problems=[], _verified_redundancy_enabled=True)
    apply_standard_5580_capabilities(quick, controller)
    assert controller._metadata_problems and controller.programs[0].cls == 'Standard'
    controller.tasks = []
    root.minor = 12
    apply_standard_5580_capabilities(quick, controller)
    assert controller.programs[0].cls == 'Standard'
    assert not hasattr(controller, '_omit_embedded_ethernet')
