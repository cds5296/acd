import struct
import pytest
from acd.l5x.aoi_contract import execution_word, ordered_declarations


def declaration(scope, ordinal):
    return bytes(10) + struct.pack('<II', scope, ordinal)


def test_declaration_order_uses_own_identity_not_input_order():
    a, b = declaration(0x70168, 5), declaration(0x70168, 2)
    assert ordered_declarations([(1, a), (9, b)]) == [(9, b), (1, a)]


@pytest.mark.parametrize('rows', [[(1, b'x')], [(1, declaration(3, 1)), (2, declaration(3, 1))], [(1, declaration(3, 1)), (2, declaration(4, 2))]])
def test_ambiguous_declarations_fail(rows):
    with pytest.raises(ValueError):
        ordered_declarations(rows)


def test_prescan_word_is_source_backed():
    assert execution_word({0x194: struct.pack('<I', 1)}, 0x194) == 'true'
    assert execution_word({}, 0x194) is None
    with pytest.raises(ValueError):
        execution_word({0x194: b'\x02\x00\x00\x00'}, 0x194)

def test_normal_converter_identifies_unreadable_parameter(monkeypatch, tmp_path):
    from pathlib import Path
    from acd.api import ConvertAcdToL5x
    from acd.l5x.elements import ParameterBuilder
    def bad_alias(builder):
        raise ValueError('Invalid AOI parameter alias target')
    monkeypatch.setattr(ParameterBuilder, 'build', bad_alias)
    source = Path(__file__).resolve().parents[1] / 'resources' / 'ACDTestsWithAOI.ACD'
    with pytest.warns(RuntimeWarning):
        result = ConvertAcdToL5x(source, tmp_path / 'preview.L5X',
                                 rx_attribute_layout='complete-counted').extract()
    items = [i for i in result.diagnostics if i['code']=='aoi-declaration']
    assert items and all(i['owner'].startswith('AddOnInstruction/') and i['object_id'] for i in items)
    assert all(i['reason']=='Invalid AOI parameter alias target' for i in items)


@pytest.mark.parametrize('names,expected', [
    (['Logic'], ('false', 'false')),
    (['Logic', 'Postscan'], (None, 'false')),
    (['Logic', 'EnableInFalse'], ('false', None)),
    (['Logic', 'Other'], (None, None)),
    (['Logic', 'Logic'], (None, None)),
    ([], (None, None)),
])
def test_absent_mode_only_on_an_unambiguous_owned_routine_collection(names, expected):
    import sqlite3
    from types import SimpleNamespace
    from acd.l5x.aoi_contract import absent_scan_modes
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE comps(object_id,parent_id,comp_name,record_type,record)')
    db.execute("INSERT INTO comps VALUES(2,1,'RxRoutineCollection',256,NULL)")
    raw = bytearray(82)
    struct.pack_into('<I4xHH', raw, 0, 2, 53, 0x338)
    db.executemany('INSERT INTO comps VALUES(?,2,?,256,?)', [(i,n,raw) for i,n in enumerate(names,3)])
    definition = SimpleNamespace(cip_type=0x338, record_format_version=21)
    assert absent_scan_modes(db.cursor(), 1, definition) == expected
    if names == ['Logic']:
        assert absent_scan_modes(db.cursor(), 1, definition, ('prescan',)) == ('false',)
    db.execute("INSERT INTO comps VALUES(12,1,'RxRoutineCollection',256,NULL)")
    assert absent_scan_modes(db.cursor(), 1, definition) == (None, None)
    db.close()
