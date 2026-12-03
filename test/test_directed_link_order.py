from xml.etree import ElementTree

from acd.l5x import sfc_graph


def test_directed_link_order_uses_export_ids_and_preserves_multiplicity(monkeypatch):
    nodes = [
        dict(kind='Stop', object_id=90-i, label=i, x=20*i, y=0,
             operand=f'Stop{i}', desc_x=0, desc_y=0)
        for i in range(12)
    ]
    endpoints = [(11, 2), (2, 10), (2, 1), (2, 10)]
    links = [dict(label=i, source=90-src, destination=90-dst)
             for i, (src, dst) in enumerate(endpoints)]
    sheet = dict(nodes=nodes, links=links, boxes=[], attachments=[], text_issue=None)
    monkeypatch.setattr(sfc_graph, 'inspect_chart', lambda *args: [sheet])
    monkeypatch.setattr(sfc_graph, 'routine_names', lambda *args: {})
    xml, _ = sfc_graph.chart_xml(None, 1, None, {})
    assert [(int(node.get('FromID')), int(node.get('ToID')))
            for node in ElementTree.fromstring(xml).findall('DirectedLink')] == [
                (2, 1), (2, 10), (2, 10), (11, 2)]
