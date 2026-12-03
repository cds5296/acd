from acd.l5x.sfc_graph import ordered_chart_nodes


def test_source_operands_order_verified_steps_and_transitions():
    steps = [dict(kind='Step', label=i, mode=state, y=y, operand=name)
             for i, (state, y, name) in enumerate([(0x11, 100, 'Third'), (0x12, 0, 'First'),
                                                    (0x11, 200, 'Second')])]
    transitions = [dict(kind='Transition', label=10+i, operand=name)
                   for i, name in enumerate(['Z', 'alpha', 'Beta'])]
    nodes, valid = ordered_chart_nodes(steps + transitions)
    assert valid
    assert [n['operand'] for n in nodes] == ['First', 'Second', 'Third', 'Beta', 'Z', 'alpha']


def test_tied_or_unverified_operands_keep_label_order():
    transitions = [dict(kind='Transition', label=i, operand=name)
                   for i, name in enumerate(['third', 'same', 'same'])]
    nodes, _ = ordered_chart_nodes(transitions[::-1])
    assert nodes == transitions
