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
