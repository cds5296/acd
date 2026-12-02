from pathlib import Path
import codecs
import pytest
from xml.etree import ElementTree as ET
from acd.api import ConvertAcdToL5x


@pytest.mark.parametrize("pretty", [True, False])
def test_xml_byte_order_mark_matches_studio(tmp_path, pretty):
    stem = Path(__file__).resolve().parents[1] / "resources" / "ACDTestsWithAOI"
    target = tmp_path / "preview.L5X"
    ConvertAcdToL5x(stem.with_suffix(".ACD"), target, pretty_print=pretty).extract()
    for path in (target, stem.with_suffix(".L5X")):
        assert path.read_bytes().startswith(codecs.BOM_UTF8 + b"<?xml")
        assert ET.parse(path).getroot().tag == "RSLogix5000Content"

def test_structural_framing_preserves_literal_markup_and_mixed_text():
    from acd.l5x.xml_framing import studio_document
    xml = '<Controller><Tags></Tags><Rich>before<X/>after<![CDATA[<Tags></Tags>]]></Rich></Controller>'
    assert studio_document(xml) == '<Controller>\n<Tags/>\n<Rich>before<X/>after<![CDATA[<Tags></Tags>]]></Rich>\n</Controller>\n'

def test_empty_element_only_section_has_no_text_node():
    from acd.l5x.xml_framing import studio_document
    xml = '<Controller><LocalTags></LocalTags></Controller>'
    assert '<LocalTags></LocalTags>' in studio_document(xml)

def test_description_framing_keeps_split_cdata_contiguous():
    from acd.l5x.xml_framing import studio_document
    body = '<![CDATA[part]]]]><![CDATA[>two]]>'
    assert studio_document('<Description>' + body + '</Description>') == (
        '<Description>\n' + body + '\n</Description>\n')


def test_studio_wraps_only_after_a_complete_eleventh_attribute():
    from acd.l5x.xml_framing import studio_document
    attrs = ''.join(f' A{i}="x = y"' for i in range(11))
    assert studio_document('<Module' + attrs + '/>') == '<Module' + attrs + '\n/>\n'
    assert studio_document('<Module' + attrs + ' B="1"/>') == '<Module' + attrs + '\n B="1"/>\n'
    short = '<Module' + attrs[:attrs.index(' A10')] + '/>'
    assert studio_document(short) == short + '\n'
    payload = '<![CDATA[<Module' + attrs + '/>]]>'
    assert studio_document('<Text>' + payload + '</Text>') == '<Text>\n' + payload + '\n</Text>\n'


@pytest.mark.parametrize('name', ['Comment', 'Data', 'DefaultData', 'DataValueMember', 'Text', 'Line'])
def test_only_cdata_payloads_get_studio_framing(name):
    from acd.l5x.xml_framing import studio_document
    opening = '<' + name + ' A="1">'
    closing = '</' + name + '>'
    literal = '<![CDATA[  a]]]]><![CDATA[>b  ]]>'
    assert studio_document(opening + literal + closing) == opening + '\n' + literal + '\n' + closing + '\n'
    for mixed in ('x' + literal, literal + 'x', literal + '<Unknown/>'):
        assert studio_document(opening + mixed + closing) == opening + mixed + closing + '\n'
    vendor = '<ExtendedProperties><public>' + opening + literal + closing + '</public></ExtendedProperties>'
    assert studio_document(vendor) == vendor + '\n'
