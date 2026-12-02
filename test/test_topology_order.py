from types import SimpleNamespace

import pytest

from acd.l5x.module_order import order_modules


def module(name, parent, address, transport='EN', parent_port=2):
    ports = {1: SimpleNamespace(kind=transport, address=address),
             2: SimpleNamespace(kind='EN', address=None),
             3: SimpleNamespace(kind='ICP', address=None)}
    return SimpleNamespace(name=name, parent_module=parent, parent_mod_port_id=parent_port,
                           _physical_profile=SimpleNamespace(ports=ports),
                           _profile_directions={1: True, 2: False, 3: False})


def test_numeric_network_and_slot_order_with_explicit_ancestry():
    modules = [module('Far', 'Root', '192.0.2.100'), module('Near', 'Root', '192.0.2.20'),
               module('Twelve', 'Near', '12', 'ICP', 3), module('Three', 'Near', '3', 'ICP', 3),
               module('Root', 'Root', '0')]
    assert [m.name for m in order_modules(modules)] == ['Root', 'Near', 'Three', 'Twelve', 'Far']


def test_unnamed_leaves_sort_by_their_unique_attachment():
    leaves = [module('?', 'Chassis', addr, 'ICP', 3) for addr in ('9', '1')]
    chassis = module('Chassis', 'Chassis', '0')
    assert order_modules([*leaves, chassis]) == [chassis, leaves[1], leaves[0]]
    with pytest.raises(ValueError, match='Unknown parent'):
        order_modules([chassis, *leaves, module('X', '?', '2', 'ICP', 3)])


@pytest.mark.parametrize('children', [
    [module('A', 'R', '192.0.2.2'), module('B', 'R', '192.0.2.2')],
    [module('A', 'B', '192.0.2.1'), module('B', 'A', '192.0.2.2')],
    [module('A', 'Absent', '192.0.2.1')], [module('A', 'R', 'unverified')],
    [module('A', 'R', '0', 'ICP', 2)], [module('A', 'R', None)],
])
def test_ambiguous_missing_and_mismatched_attachments_refuse_reordering(children):
    with pytest.raises(ValueError):
        order_modules([module('R', 'R', '0'), *children])
