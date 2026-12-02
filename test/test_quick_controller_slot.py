from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree as ET

from acd.api import ConvertAcdToL5x
from acd.l5x.controller_fields import apply_controller_slot


def test_slot_requires_matching_root_identity_and_bounded_number():
    module = SimpleNamespace(name='Local', parent_module='Local', vendor=1, product_type=14,
                             product_code=168, major=34, minor=11)
    controller = SimpleNamespace(name='Project', modules=[module], _metadata_problems=[])
    root = ET.fromstring('<QuickInfo Name="Project"><DeviceIdentity VendorID="1" ProductType="14" '
                         'ProductCode="168" MajorRevision="34" MinorRevision="11"/></QuickInfo>')
    apply_controller_slot(root, controller)
    assert not hasattr(module, '_controller_slot')
    slot = ET.SubElement(root, 'ControllerSlot', SlotNumber='4')
    apply_controller_slot(root, controller)
    assert module._controller_slot == 4
    del module._controller_slot
    slot.set('SlotNumber', '255')
    apply_controller_slot(root, controller)
    assert not hasattr(module, '_controller_slot')
    slot.set('SlotNumber', '0')
    module.major = 32
    apply_controller_slot(root, controller)
    assert not hasattr(module, '_controller_slot')
    assert len(controller._metadata_problems) == 2


def test_bundled_chassis_slot_survives_default_conversion(tmp_path):
    stem = Path(__file__).resolve().parents[1] / 'resources' / 'ACDTestsEmptyRedundant'
    output = tmp_path / 'preview.L5X'
    ConvertAcdToL5x(stem.with_suffix('.ACD'), output).extract()
    query = ".//Modules/Module[@Name='Local']/Ports/Port[@Type='ICP']"
    assert ET.parse(stem.with_suffix('.L5X')).find(query).get('Address') == '0'
    assert ET.parse(output).find(query).get('Address') == '0'
