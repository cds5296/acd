import sqlite3
from types import SimpleNamespace
from acd.l5x.tag_classes import apply_controller_classes


def test_classes_require_a_safety_task_controller_scope_and_unique_live_declaration():
    conn = sqlite3.connect(':memory:')
    conn.execute('CREATE TABLE comps(object_id, parent_id, comp_name, record_type)')
    conn.executemany('INSERT INTO comps VALUES (?,?,?,?)', [
        (2,1,'RxTagCollection',0), (3,2,'One',256), (4,2,'Two',257),
        (5,2,'Alias',257), (6,2,'Duplicate',256), (6,2,'Duplicate',257),
        (11,10,'RxTagCollection',0), (7,11,'Foreign',257)])
    def tag(oid, kind='Base'):
        return SimpleNamespace(_source_oid=oid, tag_type=kind, name=str(oid),
                               _verified_controller_class_layout=True)
    tags = [tag(3),tag(4),tag(5,'Alias'),tag(6),tag(7)]
    controller = SimpleNamespace(tasks=[], tags=tags, _metadata_problems=[])
    apply_controller_classes(controller, conn, 1)
    assert all(not hasattr(t,'cls') for t in tags)
    controller.tasks.append(SimpleNamespace(cls='Safety'))
    apply_controller_classes(controller, conn, 1)
    assert [getattr(t,'cls',None) for t in tags] == ['Standard','Safety',None,None,None]
    assert len(controller._metadata_problems) == 2
    conn.close()
