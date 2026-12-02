from xml.etree import ElementTree as ET

import pytest

from acd.l5x.elements import ConsumeInfo, ProduceInfo, Tag


@pytest.mark.parametrize("kind", ["Produced", "Consumed", "Base"])
def test_tag_child_order_with_annotations_and_value(kind):
    tag = Tag("Tag", "Example", kind, "DINT", None, "Read/Write", None, None, 0,
              [("", "Doc </Tag>"), (".0", "Bit <0>")])
    if kind == "Produced":
        tag.produce_info = ProduceInfo("Info", "2", "false", "true", None, None, None)
    elif kind == "Consumed":
        tag.consume_info = ConsumeInfo("Info", "Module", "Remote", "1", "10", "false")
    tag._source_value_xml = '<Data Format="L5K"><![CDATA[17]]></Data>'

    element = ET.fromstring(tag.to_xml())
    info = {"Produced": ["ProduceInfo"], "Consumed": ["ConsumeInfo"], "Base": []}[kind]
    assert [child.tag for child in element] == info + ["Description", "Comments", "Data"]
    assert element.findtext("Description").strip() == "Doc </Tag>"
    assert element.findtext("Comments/Comment") == "Bit <0>"
    assert element.findtext("Data") == "17"
