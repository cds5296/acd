import struct

import pytest

from test_st_export import graph, _line, _rx


@pytest.mark.parametrize('suffix', [':2:I', ':O'])
@pytest.mark.parametrize('problem', [None, 'foreign routine', 'wrong stored id', 'wrong declaration'])
def test_only_an_owned_tag_reference_can_expand_a_module_carrier(graph, suffix, problem):
    cur, build = graph
    module = bytearray(_rx(0x69, 0, [(0x140, struct.pack('<I', 30)), (2, b'')]))
    struct.pack_into('<H', module, 8, 166)
    cur.execute('UPDATE comps SET record=? WHERE object_id=40', (module,))
    carrier = bytearray(_rx(0x6b, 0xc4))
    struct.pack_into('<H', carrier, 8, 62 if problem == 'wrong declaration' else 63)
    struct.pack_into('<I', carrier, 70, 22 if problem == 'wrong stored id' else 50)
    cur.execute('INSERT INTO comps VALUES(?,?,?,?)', (50, 2, '&00000028' + suffix, carrier))
    if problem == 'foreign routine':
        cur.execute('UPDATE comps SET parent_id=88 WHERE object_id=100')
    original = '@00000032@.Data // literal &00000028' + suffix
    decoder = build([21], [(21, _line(original))])
    expected = original if problem else 'ActualModule' + suffix + '.Data // literal &00000028' + suffix
    assert decoder.decode(100) == [expected]
    assert bool(decoder.diagnostics[100]) == bool(problem)
