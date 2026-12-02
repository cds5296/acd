"""Classes of live, controller-owned declarations on verified layouts."""


def apply_controller_classes(controller, cursor, root_id):
    if not any(getattr(task, 'cls', None) == 'Safety' for task in controller.tasks):
        return
    rows = cursor.execute(
        "SELECT t.object_id, t.record_type FROM comps t JOIN comps c ON t.parent_id=c.object_id "
        "WHERE c.parent_id=? AND c.comp_name='RxTagCollection' AND c.record_type!=512 "
        "AND t.record_type!=512", (root_id,))
    classes = {}
    for oid, kind in rows:
        classes[oid] = None if oid in classes else {256: 'Standard', 257: 'Safety'}.get(kind)
    for tag in controller.tags:
        if tag.tag_type == 'Alias' or not getattr(tag, '_verified_controller_class_layout', False):
            continue
        tag.cls = classes.get(tag._source_oid)
        if tag.cls is None:
            controller._metadata_problems.append(f'Unresolved controller tag class for {tag.name}')
