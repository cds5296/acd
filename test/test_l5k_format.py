from acd.l5x.l5k_format import wrap_data


def test_wrapping_counts_literal_characters_across_nested_array_delimiters():
    exact = ','.join(['12345678'] * 10)
    assert wrap_data('[' + exact + ']') == '[' + exact + ']'
    assert wrap_data('[[' + exact + '],1,2]') == '[[' + exact + '],1\n\t\t,2]'
    assert wrap_data('[' + exact + ',1]') == '[' + exact + ',1\n\t\t]'


def test_string_escape_and_delimiter_characters_stay_inside_one_token():
    text = "'" + 'x' * 80 + "$'$,[]'"
    assert wrap_data('[5,' + text + ',-4]') == '[5,' + text + '\n\t\t,-4]'
    unsupported = '[' + '2,' * 82 + '?]'
    assert wrap_data(unsupported) == unsupported


def test_explicit_values_wrap_while_declaration_defaults_stay_unwrapped():
    import struct
    from xml.etree import ElementTree as ET
    from acd.l5x.module_config import integer_config
    from acd.l5x.values import ValueEncoder

    words = [120] + [-12345] * 29
    raw = struct.pack('<30i', *words)
    literal = '[' + ','.join(map(str, words)) + ']'
    encoder = ValueEncoder({}, {})
    def data(default):
        xml = encoder.encode('DINT', raw, '30', default_data=default)
        return ET.fromstring('<Root>' + xml + '</Root>')[0].text
    config = integer_config({0x64: struct.pack('<4I', 30, 0, 0, 1),
                             0x65: bytes.fromhex('c4 20'), 0x66: struct.pack('<i',116) + raw[4:]})
    assert data(True) == literal
    assert data(False) == wrap_data(literal) != literal
    assert ET.fromstring(config).findtext('Data') == wrap_data(literal.replace('[120,', '[116,'))
