"""Source-owned annotation carriers for rack-optimized modules."""
from collections import Counter, defaultdict
import re
import struct

from acd.record.rx import RxGeneric


def rack_instance(nodes):
    if len(nodes) != 1 or nodes[0] is None or not re.fullmatch(r'[0-9]{1,5}', nodes[0]):
        raise ValueError('Invalid or duplicate rack annotation instance')
    value = int(nodes[0])
    if value > 0xffff:
        raise ValueError('Rack annotation instance is outside the class instance range')
    return value


def carrier(raw, owner, instance):
    record = RxGeneric.from_bytes(raw)
    if (record.cip_type, record.record_format_version, record.comment_id) != (0x6b, 63, instance):
        raise ValueError('Rack annotation class, revision or instance disagrees')
    owners = [bytes(a.value) for a in record.extended_records if a.attribute_id == 0x66]
    if owners != [struct.pack('<I', owner)]:
        raise ValueError('Rack annotation does not point back to its module')
    return record


def route_rack_tags(controller, cursor):
    modules = [m for m in getattr(controller, 'modules', ())
               if getattr(getattr(m, '_physical_profile', None), 'rack_roles', ())]
    if not modules:
        return []
    tags = defaultdict(list)
    for tag in getattr(controller, '_internal_tags', ()):
        tags[tag._source_oid].append(tag)
    scopes = defaultdict(list)
    for oid, scope in cursor.execute(
            "SELECT m.object_id,c.parent_id FROM comps m JOIN comps c ON c.object_id=m.parent_id "
            "WHERE c.comp_name='RxMapDeviceCollection' AND c.record_type!=512 AND m.record_type!=512"):
        scopes[oid].append(scope)
    records = defaultdict(list)
    for scope, oid, raw in cursor.execute(
            "SELECT c.parent_id,t.object_id,t.record FROM comps t JOIN comps c ON c.object_id=t.parent_id "
            "WHERE c.comp_name='RxTagCollection' AND c.record_type!=512 AND t.record_type=1280"):
        if len(raw) >= 14 and struct.unpack_from('<HH', raw, 8) == (63, 0x6b):
            records[scope, struct.unpack_from('<H', raw, 12)[0]].append((oid, raw))
    claims = []
    for module in modules:
        module._rack_tags = {}
        module._rack_issues = []
        for role, nodes in module._physical_profile.rack_roles:
            try:
                instance = rack_instance(nodes)
                owners = scopes[module._record_oid]
                candidates = records[owners[0], instance] if len(owners) == 1 else ()
                if len(candidates) != 1:
                    raise ValueError('Rack annotation has no unique declaration in the owning controller')
                oid, raw = candidates[0]
                carrier(raw, module._record_oid, instance)
                matches = tags[oid]
                if len(matches) != 1 or not matches[0]._l5x_exclude:
                    raise ValueError('Rack annotation carrier is missing or exported separately')
                claims.append((module, role, matches[0]))
            except (ValueError, EOFError, struct.error) as exc:
                module._rack_issues.append(dict(code='rack-annotation', owner=module.name + '/' + role, reason=str(exc)))
    counts = Counter(tag._source_oid for _, _, tag in claims)
    for module in controller.modules:
        counts.update(getattr(module, '_io_tags', {}).keys())
        config = getattr(module, '_config_tag', None)
        if config is not None:
            counts[config._source_oid] += 1
    result = []
    for module, role, tag in claims:
        if counts[tag._source_oid] != 1:
            module._rack_issues.append(dict(code='rack-annotation', owner=module.name + '/' + role,
                                            reason='Competing claims for the same rack annotation carrier'))
            continue
        module._rack_tags[role] = tag
        result.append(tag)
    return result


def rack_xml(tags):
    if not tags:
        return ''
    from acd.l5x.annotations import annotation_xml
    parts = [f'<{role}>' + annotation_xml(tags[role]) + f'</{role}>'
             for role in ('InAliasTag', 'OutAliasTag') if role in tags]
    return '<RackConnection>' + ''.join(parts) + '</RackConnection>'
