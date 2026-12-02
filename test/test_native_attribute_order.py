from acd.l5x.xml_framing import order_opening, studio_document


def test_order_only_changes_position_of_known_attributes():
    before = '<Tag ExternalAccess="Read Only" TagType="Alias" AliasFor="a=b&amp;c" Name="A"/>'
    assert order_opening('Tag', 'Tags', before) == (
        '<Tag Name="A" TagType="Alias" AliasFor="a=b&amp;c" ExternalAccess="Read Only"/>')
    for unsafe in (before.replace('AliasFor=', 'FutureField='), before.replace('AliasFor=', 'Name=')):
        assert order_opening('Tag', 'Tags', unsafe) == unsafe
    assert order_opening('Tag', 'OtherParent', before) == before


def test_preserves_vendor_xml_and_cdata_that_look_like_tags():
    document = '<Root><ExtendedProperties><Tags><Tag ExternalAccess="None" Name="A"/></Tags></ExtendedProperties>' + (
        '<Text><![CDATA[<Tag ExternalAccess="None" Name="A"/>]]></Text></Root>')
    output = studio_document(document)
    assert output.count('<Tag ExternalAccess="None" Name="A"/>') == 2
