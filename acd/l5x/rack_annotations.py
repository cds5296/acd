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


def carrier(raw, owner, instance, *, adapter_alias=False):
    record = RxGeneric.from_bytes(raw)
    if (record.cip_type, record.record_format_version, record.comment_id) != (0x6b, 63, instance):
        raise ValueError('Rack annotation class, revision or instance disagrees')
    owners = [bytes(a.value) for a in record.extended_records if a.attribute_id == 0x66]
    if owners != [struct.pack('<I', owner)] and not (not owners and adapter_alias):
        raise ValueError('Rack annotation does not point back to its module')
    return record


def profile_slot(module):
    profile = getattr(module, '_physical_profile', None)
    ports = list(getattr(profile, 'ports', {}).values())
    if len(ports) == 1 and ports[0].kind == 'PointIO':
        return ports[0].address
    return None


def adapter_alias(raw, symbol, module, role, parents, slots, scope, cursor):
    """Corroborate a rack alias with its physical attachment and backing tag."""
    match = re.fullmatch(r'&([0-9a-fA-F]{8}):([0-9]{1,3}):([IO])', symbol or '')
    if not match or {'InAliasTag': 'I', 'OutAliasTag': 'O'}.get(role) != match[3]:
        return False
    adapter, slot, direction = match.groups()
    if (parents != [int(adapter, 16)] or slots != [module._record_oid]
            or slot != str(getattr(module, '_slot', None)) or slot != profile_slot(module)):
        return False
    if len(raw) < 688 or struct.unpack_from('<I', raw, 78)[0] != 2:
        return False
    if struct.unpack_from('<II', raw, 82) != (1, 590):
        return False
    attr, size = struct.unpack_from('<II', raw, 680)
    declared, = struct.unpack_from('<I', raw, 74)
    if attr != 0x65 or size != (24 + len(slot)) * 2 or declared + 78 != 688 + size:
        return False
    value = raw[688:]
    from acd.record.attribute_bounds import counted_layout_enabled
    if len(value) != size and (counted_layout_enabled() or len(value) != size - 4):
        return False
    try:
        prefix = value[:42].decode('utf-16-le')
    except UnicodeDecodeError:
        return False
    pointer = re.fullmatch(r'@([0-9a-fA-F]{8})@\.@[0-9a-fA-F]{8}@', prefix)
    if not pointer:
        return False
    # Validate the bytes actually supplied. The slot is independently owned
    # by the carrier symbol and physical port, including in the shorter slice.
    expected = (prefix + '[' + slot + ']\0').encode('utf-16-le')
    if value != expected[:len(value)]:
        return False
    rows = cursor.execute(
        "SELECT t.comp_name FROM comps t JOIN comps c ON c.object_id=t.parent_id "
        "WHERE t.object_id=? AND c.parent_id=? AND c.comp_name='RxTagCollection' "
        "AND t.record_type!=512 AND c.record_type!=512", (int(pointer[1], 16), scope)).fetchall()
    return (len(rows) == 1 and isinstance(rows[0][0], str)
            and rows[0][0].lower() == ('&' + adapter + ':' + direction).lower())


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
    parents = defaultdict(list)
    slots = defaultdict(list)
    for member in controller.modules:
        parents[member.name].append(getattr(member, '_record_oid', None))
        slot = profile_slot(member)
        if slot is not None:
            slots[member.parent_module, slot].append(member._record_oid)
    records = defaultdict(list)
    for scope, oid, symbol, raw in cursor.execute(
            "SELECT c.parent_id,t.object_id,t.comp_name,t.record FROM comps t JOIN comps c ON c.object_id=t.parent_id "
            "WHERE c.comp_name='RxTagCollection' AND c.record_type!=512 AND t.record_type=1280"):
        if len(raw) >= 14 and struct.unpack_from('<HH', raw, 8) == (63, 0x6b):
            records[scope, struct.unpack_from('<H', raw, 12)[0]].append((oid, symbol, raw))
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
                oid, symbol, raw = candidates[0]
                parent = getattr(module, 'parent_module', None)
                alias = adapter_alias(raw, symbol, module, role, parents.get(parent),
                                      slots.get((parent, profile_slot(module))), owners[0], cursor)
                carrier(raw, module._record_oid, instance, adapter_alias=alias)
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
