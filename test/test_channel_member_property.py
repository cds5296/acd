import struct
from types import SimpleNamespace
from xml.etree import ElementTree as ET

from acd.l5x.annotations import annotation_xml
from acd.record.comments import CommentsRecord


def test_member_property_requires_a_bounded_selector_and_typed_operand():
    entry = (0, 0, 0, 'payload', 11, 0x1006b, '.!00000042', 0, 0)
    for prop in (0x100, 0x500):
        data = bytes(26) + struct.pack('<I', prop)
        record = SimpleNamespace(record=SimpleNamespace(record_buffer=data))
        assert CommentsRecord.member_property(record, entry) == prop
        record.record.record_buffer = data[:-1]
        assert CommentsRecord.member_property(record, entry) is None


def test_comment_and_unit_with_the_same_operand_remain_distinct():
    tag = SimpleNamespace(_comments=[('.Channel', 'Input')], _engineering_units=[('.Channel', 'deg')],
                          _sanitize_xml_text=lambda text: text)
    node = ET.fromstring('<InputTag>' + annotation_xml(tag) + '</InputTag>')
    assert [(e.tag, e.attrib, e.text) for parent in node for e in parent] == [
        ('Comment', {'Operand': '.Channel'}, 'Input'),
        ('EngineeringUnit', {'Operand': '.Channel'}, 'deg')]
