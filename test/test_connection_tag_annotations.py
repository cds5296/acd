from types import SimpleNamespace as N
from xml.etree import ElementTree as ET
from acd.l5x.connection_fields import connections_xml, route_io_tags
from acd.l5x.elements import Module, Tag


def setup(refs):
    tag = N(_source_oid=9, _l5x_exclude=True, _hex_member_map={}, _comments=[('.2', 'x<y & z')],
            _sanitize_xml_text=Tag._sanitize_xml_text)
    module = Module('M','M','C',1,2,3,1,0,'P',1,'false','false')
    module._source_connections = [({'Name':'A&B','Type':'Input','RPI':'200'},refs)]
    module._connection_issues = []
    return N(tags=[],_internal_tags=[tag],modules=[module]), module


def test_owned_input_tag_payload_and_header_without_optional_method():
    controller, module = setup({'InputTag':9})
    assert route_io_tags(controller) == controller._internal_tags
    node = ET.fromstring(module.to_xml()).find('Communications')
    assert node.attrib == {}
    conn = node.find('Connections/Connection')
    assert conn.get('Name') == 'A&B'
    comment = conn.find('InputTag/Comments/Comment')
    assert (comment.get('Operand'),comment.text) == ('.2','x<y & z')
    assert conn.find('OutputTag') is None


def test_missing_duplicate_and_ordinary_targets_are_reported_without_routing():
    for refs, exported, expected in [({'InputTag':9,'OutputTag':9},False,2),
                                     ({'InputTag':12},False,1),({'InputTag':9},True,1)]:
        controller, module = setup(refs)
        controller._internal_tags[0]._l5x_exclude = not exported
        assert route_io_tags(controller) == []
        assert len(module._connection_issues) == expected
        assert ET.fromstring(connections_xml(module)).find('InputTag') is None
