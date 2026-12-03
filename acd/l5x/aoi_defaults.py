"""Read AOI defaults from the scoped, typed default-instance declaration."""
from collections import defaultdict
from dataclasses import dataclass
import math
import struct
from acd.record.rx import RxGeneric
from acd.l5x.numeric_values import dimensions


@dataclass(frozen=True)
class DefaultPrefix:
    data: bytes
    declared_size: int


def scoped_rows(cursor, root, collection, condition, args):
    return cursor.execute(
        "SELECT t.object_id,t.comp_name,t.record,t.record_type FROM comps t "
        "JOIN comps p ON p.object_id=t.parent_id WHERE p.parent_id=? AND p.comp_name=? "
        "AND p.record_type!=512 AND t.record_type!=512 AND " + condition,
        (root, collection, *args)).fetchall()


def templates(cursor, root, layouts, comps_path):
    result = defaultdict(list)
    padded = {}
    rows = scoped_rows(cursor, root, 'RxTagCollection', 't.record_type IN (264,265)', ())
    for oid, name, raw, classification in rows:
        if not name.startswith('__DEFVAL_'):
            continue
        try:
            tag = RxGeneric.from_bytes(raw)
            if (tag.cip_type, tag.record_format_version) != (0x6b, 63):
                continue
            types = scoped_rows(cursor, root, 'RxDataTypeCollection',
                                't.object_id=?', (tag.main_record.data_type,))
            if len(types) != 1:
                continue
            _, type_name, type_bytes, _ = types[0]
            typ = RxGeneric.from_bytes(type_bytes)
            data_revision = {150: 36, 171: 36, 174: 38, 177: 38}.get(typ.record_format_version)
            if typ.cip_type != 0x6c or data_revision is None:
                continue
            if name != f'__DEFVAL_{typ.comment_id:08X}':
                continue
            instances = scoped_rows(cursor, root, 'RxDataCollection',
                                    't.object_id=?', (tag.main_record.data_table_instance,))
            value = None
            if len(instances) == 1:
                instance = RxGeneric.from_bytes(instances[0][2])
                if (instance.cip_type, instance.record_format_version) == (0x6a, data_revision):
                    payloads = [bytes(a.value) for a in instance.extended_records if a.attribute_id == 0x66]
                    if len(payloads) == 1:
                        value = payloads[0]
                    elif not payloads and data_revision == 36 and type_name.upper() in layouts:
                        from acd.l5x.values import bounded_value_prefix
                        size = layouts[type_name.upper()].size
                        prefix = bounded_value_prefix(cursor, instances[0][0], size)
                        if prefix is not None:
                            value = DefaultPrefix(prefix, size)
                    elif not payloads and data_revision == 38 and type_name.upper() in layouts:
                        padded.setdefault(instances[0][0], []).append(
                            (type_name, oid, instances[0][2], layouts[type_name.upper()].size))
            result[type_name].append((oid, classification, value))
        except (ValueError, EOFError, struct.error):
            continue
    if padded and comps_path is not None:
        from acd.record.attribute_bounds import counted_layout_enabled
        if counted_layout_enabled():
            from acd.l5x.aoi_template_extent import recover
            for type_name, tag_oid, payload in recover(comps_path, padded):
                records = result[type_name]
                if len(records) == 1 and records[0][0] == tag_oid:
                    records[0] = (*records[0][:2], payload)
    return result


def member_default(encoder, layout, data, declaration):
    if isinstance(data, DefaultPrefix):
        if data.declared_size != layout.size or len(data.data) != layout.size - 4:
            raise ValueError('Incorrectly sized AOI default prefix')
        data = data.data
    elif data is None or len(data) != layout.size:
        raise ValueError('Missing or incorrectly sized AOI default instance')
    members = [m for m in layout.members if m.name == declaration.name]
    if len(members) != 1:
        raise ValueError('Missing or ambiguous AOI default member')
    member = members[0]
    shape = dimensions(declaration.dimensions)
    if member.data_type != declaration.data_type or member.dimensions != shape:
        raise ValueError('Default member layout differs from the scoped declaration')
    start = member.offset
    if start < 0:
        raise ValueError('Invalid default member offset')
    if member.bit is not None:
        byte = start + member.bit // 8
        if member.data_type != 'BOOL' or shape or member.bit < 0 or byte >= len(data):
            raise ValueError('Invalid AOI default bit')
        raw = bytes([(data[byte] >> (member.bit % 8)) & 1])
    else:
        count = math.prod(shape) if shape else 1
        width = ((count + 31) // 32) * 4 if shape and member.data_type == 'BOOL' else count * encoder.size(member.data_type)
        if start + width > len(data):
            raise ValueError('Default member exceeds its containing instance')
        raw = data[start:start + width]
    return encoder.encode(member.data_type, raw, declaration.dimensions, declaration.radix, default_data=True)


def aoi_class(template_type, tasks):
    if not any(getattr(task, 'cls', None) == 'Safety' for task in tasks):
        return None
    return {264: 'Standard', 265: 'Safety'}.get(template_type)


def attach_defaults(controller, cursor, encoder, comps_path):
    if not controller.aois:
        return
    roots = cursor.execute('SELECT object_id FROM comps WHERE parent_id=0 AND record_type=256').fetchall()
    table = templates(cursor, roots[0][0], encoder.layouts, comps_path) if len(roots) == 1 else {}
    for aoi in controller.aois:
        # A protected definition has no readable declarations to receive defaults.
        if aoi.parameters is None or aoi.local_tags is None:
            continue
        layout = encoder.layouts.get(aoi.name.upper())
        candidates = table.get(aoi.name, ())
        if len(candidates) != 1 or layout is None:
            aoi._declaration_issues.append(dict(code='aoi-defaults', owner=aoi.name,
                                                reason='Missing or ambiguous typed AOI default instance or layout'))
            continue
        oid, template_class, data = candidates[0]
        aoi.cls = aoi_class(template_class, controller.tasks)
        for decl in [*aoi.parameters, *aoi.local_tags]:
            if getattr(decl, '_l5x_exclude', False):
                continue
            if getattr(decl, 'tag_type', None) == 'Alias' or getattr(decl, 'usage', None) == 'InOut':
                continue
            if (decl.name, getattr(decl, 'usage', None)) in (('EnableIn','Input'),('EnableOut','Output')):
                continue
            try:
                decl._default_xml = member_default(encoder, layout, data, decl)
            except (ValueError, KeyError, struct.error) as exc:
                aoi._declaration_issues.append(dict(code='aoi-defaults', owner=aoi.name + '/' + decl.name,
                                                    object_id=oid, reason=str(exc)))
