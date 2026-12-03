import pytest
from acd.l5x.sfc_graph import ordered_chart_nodes


@pytest.mark.parametrize(('modes','order','accepted'), [
    ([0x11, 0x11, 0x12], [3, 1, 2], True),
    ([0x12, 0x11, 0x12], [1, 2, 3], False),
    ([0x11, 0x10, 0x12], [1, 2, 3], False),
    ([0x11, 0x11, 0x11], [1, 2, 3], False),
])
def test_only_unique_source_state_reorders_steps(modes, order, accepted):
    nodes = [dict(kind='Step', label=i, mode=m, y=0 if m == 0x12 else 100 + i) for i,m in enumerate(modes, 1)]
    ordered, confirmed = ordered_chart_nodes([*reversed(nodes), dict(kind='Transition', label=0)])
    assert confirmed == accepted
    assert [n['label'] for n in ordered] == order + [0]


@pytest.mark.parametrize('other_y', [0, -1])
def test_unverified_selection_geometry_does_not_assign_initial_state(other_y):
    steps = [dict(kind='Step', mode=0x11, y=other_y, label=1),
             dict(kind='Step', mode=0x12, y=0, label=2)]
    ordered, confirmed = ordered_chart_nodes(steps)
    assert not confirmed
    assert ordered == steps
