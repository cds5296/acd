"""Recover verified MESSAGE fields for diagnostics while the full format is unresolved."""
import struct
import re
from ipaddress import IPv4Address

from acd.record.rx import RxGeneric


def parameter_fields(raw):
    record = RxGeneric.from_bytes(bytes(raw))
    if record.record_format_version != 7 or record.cip_type not in (0x8d, 0x68):
        raise ValueError('Unsupported MESSAGE record revision or class')
    metadata = [bytes(a.value) for a in record.extended_records if a.attribute_id == 1]
    if len(metadata) != 1 or len(metadata[0]) != 354:
        raise ValueError('Unsupported MESSAGE attribute layout')
    data = metadata[0]
    service, object_type, target, attribute = struct.unpack_from('<HHIH', data, 330)
    return dict(RequestedLength=str(struct.unpack_from('<H', data, 139)[0]),
                ServiceCode=f'16#{service:04x}', ObjectType=f'16#{object_type:04x}',
                TargetObject=str(target), AttributeNumber=f'16#{attribute:04x}')


def operand_target(cursor, owner, oid):
    rows = cursor.execute(
        "SELECT t.comp_name FROM comps t JOIN comps tc ON tc.object_id=t.parent_id "
        "WHERE t.object_id=? AND tc.comp_name='RxTagCollection' AND t.record_type!=512 AND tc.record_type!=512 "
        "AND (tc.parent_id=? OR tc.parent_id IN (SELECT object_id FROM comps WHERE parent_id=0 AND record_type=256))",
        (oid,owner)).fetchall()
    if len(rows)!=1:
        raise ValueError('Missing or ambiguous MESSAGE operand target')
    return rows[0][0]


def target_record(cursor, oid):
    rows = cursor.execute('SELECT record FROM comps WHERE object_id=? AND record_type!=512', (oid,)).fetchall()
    if len(rows) != 1:
        raise ValueError('Missing or ambiguous MESSAGE buffer declaration')
    return rows[0][0]


def operand(cursor, owner, raw):
    text = raw.decode('utf-16-le')
    if not text.endswith(chr(0)):
        raise ValueError('Unterminated MESSAGE operand')
    text = text[:-1]
    if not text:
        return None
    symbol = r'@([0-9a-fA-F]{8})@(\[[0-9]+\])?'
    token = re.fullmatch(symbol + r'(?:\.' + symbol + r')?', text)
    if token is None:
        raise ValueError('Unsupported MESSAGE operand expression')
    oid = int(token[1],16)
    name = operand_target(cursor, owner, oid)
    base = name + (token[2] or '')
    if token[3] is None:
        return base
    tag_type = RxGeneric.from_bytes(target_record(cursor, oid)).main_record.data_type
    members = cursor.execute("SELECT m.comp_name FROM comps m JOIN comps c ON m.parent_id=c.object_id "
        "WHERE m.object_id=? AND m.record_type!=512 AND c.record_type!=512 "
        "AND c.comp_name='RxTypeMemberCollection' AND c.parent_id=?",
        (int(token[3],16),tag_type)).fetchall()
    if len(members)!=1:
        raise ValueError('MESSAGE member does not belong to its tag type')
    return base + '.' + members[0][0] + (token[4] or '')


def route(meta, modules):
    size = struct.unpack_from('<H',meta,144)[0]
    path = meta[146:146+size]
    if size == 0:
        raise ValueError('No connection path stored in MESSAGE descriptor')
    if size==2 and path[0]==1:
        return f'1, {path[1]}'
    if path==bytes.fromhex('1f 00 00 00'):
        return 'THIS'
    if not 10<=size<=18 or path[0]!=0x12 or size!=2+path[1]+(path[1]%2):
        raise ValueError('Unsupported MESSAGE connection path')
    if path[1]%2 and path[-1]!=0:
        raise ValueError('Invalid MESSAGE path padding')
    address = str(IPv4Address(path[2:2+path[1]].decode('ascii')))
    roots = [m.name for m in modules if m.name == m.parent_module]
    matches = [m.name for m in modules if len(roots)==1 and m.parent_module==roots[0]
               and m.name!=roots[0] and m.parent_mod_port_id==2 and m._ip_address==address
               and any(kind=='EN' and addr==address for kind,addr,_ in getattr(m,'_owned_profile_ports',{}).values())]
    if len(matches)!=1:
        raise ValueError('Missing or ambiguous direct Ethernet module for MESSAGE path')
    return matches[0]


_ADDRESS_TOKENS = re.compile(r'@([0-9a-fA-F]{8})(?:@\[([0-9]+)|@\.@([0-9a-fA-F]{8}))?')
_BUFFER_OFFSETS = {0x65: 297, 0x70: 305}


class UnknownBufferLayout(ValueError):
    """The fixed-address contract is unavailable; a complete text operand can stand alone."""


def addressed_operand(cursor, owner, key, prefix, metadata, encoder):
    """Corroborate every token inside the compat boundary with a fixed address."""
    text = prefix.decode('utf-16-le')
    # Exactly two UTF-16 units are outside the boundary. Only a closing
    # delimiter and NUL can be dispensed with; every identity and digit must
    # already be visible, and the address must confirm the selection.
    match = _ADDRESS_TOKENS.fullmatch(text)
    if match is None:
        raise ValueError('Incomplete or unsupported MESSAGE operand tokens')
    oid = int(match[1], 16)
    name = operand_target(cursor, owner, oid)
    raw = target_record(cursor, oid)
    record = RxGeneric.from_bytes(raw)
    if record.record_format_version != 63 or record.cip_type not in (0x68, 0x6b):
        raise UnknownBufferLayout('Unverified MESSAGE buffer declaration layout')
    if raw[70:74] != struct.pack('<I', oid):
        raise ValueError('Conflicting MESSAGE buffer declaration identity')
    address, identity = struct.unpack_from('<II', metadata, _BUFFER_OFFSETS[key])
    base = struct.unpack_from('<I', raw, 54)[0]
    if identity in (0, 0xffffffff) or base in (0, 0xffffffff) or address in (0, 0xffffffff):
        raise UnknownBufferLayout('No verified fixed address for MESSAGE operand')
    if raw[22:26] != struct.pack('<I', identity) or address < base:
        raise ValueError('MESSAGE operand conflicts with its buffer address')

    tag = record.main_record
    dims = (tag.dimension_1, tag.dimension_2, tag.dimension_3)
    displacement = address - base
    if not match[2] and not match[3]:
        if any(dims):
            raise UnknownBufferLayout('Unsupported whole-array MESSAGE address')
        if displacement:
            raise ValueError('MESSAGE operand is not an addressed scalar')
        return name

    types = cursor.execute(
        "SELECT t.comp_name FROM comps t JOIN comps c ON c.object_id=t.parent_id "
        "WHERE t.object_id=? AND t.record_type!=512 AND c.record_type!=512 "
        "AND c.comp_name='RxDataTypeCollection'", (tag.data_type,)).fetchall()
    if len(types) > 1:
        raise ValueError('Ambiguous MESSAGE buffer type')
    if not types or encoder is None:
        raise UnknownBufferLayout('No verified MESSAGE buffer type')
    kind = types[0][0]
    if match[2]:
        index = int(match[2])
        if any(dims[1:]) or kind.upper() == 'BOOL':
            raise UnknownBufferLayout('Unsupported MESSAGE array layout')
        try:
            stride = encoder.size(kind)
        except ValueError as exc:
            raise UnknownBufferLayout(str(exc)) from exc
        if not dims[0] or index >= dims[0] or stride <= 0 or index * stride != displacement:
            raise ValueError('MESSAGE array index conflicts with its buffer address')
        return name + '[' + match[2] + ']'

    resolved = operand(cursor, owner, (text + '@\0').encode('utf-16-le'))
    layout = encoder.layouts.get(kind.upper())
    if layout is None or any(dims):
        raise UnknownBufferLayout('No verified scalar MESSAGE member layout')
    members = [m for m in layout.members if m.name == resolved[len(name) + 1:]]
    if not members or members[0].bit is not None:
        raise UnknownBufferLayout('No verified byte-aligned MESSAGE member')
    if len(members) != 1 or members[0].offset != displacement or displacement >= layout.size:
        raise ValueError('MESSAGE member conflicts with its buffer address')
    return resolved


def terminal_attribute(raw, record):
    attrs = record.extended_records
    if record.count_record != len(attrs) + 1 or record.len_record != len(raw) - 74:
        return None
    start = 82 + sum(8 + a.len_value for a in attrs)
    if start + 8 > len(raw):
        return None
    key, size = struct.unpack_from('<II', raw, start)
    prefix = raw[start + 8:]
    return key, size - len(prefix), prefix


def connected_flag(values, tail, record):
    # In v7 MESSAGE descriptors, metadata[143] has the native numeric
    # spelling. The separate mode byte changes as well. Only the following
    # two connection encodings have been verified.
    keys = set(values)
    mode = values.get(0x68)
    if tail is not None:
        key, missing, prefix = tail
        keys.add(key)
        if key == 0x68 and missing == 0:
            mode = prefix
    if record.count_record != 6 or keys != {1, 0x65, 0x66, 0x67, 0x68, 0x70} or mode is None:
        raise ValueError('Connection mode is unavailable in the bounded MESSAGE attributes')
    metadata = values[1]
    service = metadata[330:332]
    if service == bytes(2) or values.get(0x66) != service:
        raise ValueError('MESSAGE connection setting has no corroborated service')
    flag = metadata[143]
    if record.cip_type == 0x68 and flag != 2:
        raise ValueError('Unverified connection state for this MESSAGE descriptor class')
    if (flag, mode) not in ((2, b'\x02'), (1, b'\x00')):
        raise ValueError('Unverified MESSAGE connection flag and mode combination')
    return str(flag)


def packet_usage(raw, record, values, cached):
    """Read the configured connection size from bounded v7 MESSAGE metadata."""
    keys = set(values)
    if len(keys) == record.count_record - 1:
        # Compat may bound the last TLV inside its header. Its ID alone can
        # confirm this layout; never read its value beyond the selected bound.
        offset = 82 + sum(8 + a.len_value for a in record.extended_records)
        if offset + 4 <= len(raw):
            keys.add(struct.unpack_from('<I', raw, offset)[0])
    if record.count_record != 6 or keys != {1, 0x65, 0x66, 0x67, 0x68, 0x70}:
        raise ValueError('Unverified MESSAGE packet-size layout')
    metadata = values[1]
    service = metadata[330:332]
    if service == bytes(2) or values.get(0x66) != service:
        raise ValueError('MESSAGE packet size has no corroborated service')
    size = struct.unpack_from('<H', metadata, 280)[0]
    if size == 502:
        return 'false'
    if size == 4002 and cached == 'TRUE':
        return 'true'
    raise ValueError('Unverified MESSAGE packet size or large-connection state')


def inspect_message(cursor, tag, modules=(), encoder=None):
    oid = tag._source_oid
    dest = tag._data_table_instance
    if dest in (None, 0, 0xffffffff):
        raise ValueError("No MESSAGE configuration descriptor referenced by declaration")
    rows = cursor.execute(
        "SELECT m.record,tc.parent_id FROM comps t JOIN comps tc ON tc.object_id=t.parent_id "
        "JOIN comps mc ON mc.parent_id=tc.parent_id JOIN comps m ON m.parent_id=mc.object_id "
        "WHERE t.object_id=? AND m.object_id=? AND tc.comp_name='RxTagCollection' "
        "AND mc.comp_name='RxMsgCollection' AND t.record_type!=512 AND m.record_type!=512 "
        "AND tc.record_type!=512 AND mc.record_type!=512", (oid, dest)).fetchall()
    if len(rows) != 1:
        raise ValueError('Missing or ambiguous scoped MESSAGE descriptor')
    raw,owner = rows[0]
    fields = parameter_fields(raw)
    parsed = RxGeneric.from_bytes(bytes(raw))
    values = {}
    for a in parsed.extended_records:
        if a.attribute_id in values:
            raise ValueError('Duplicate MESSAGE attribute')
        values[a.attribute_id] = bytes(a.value)
    tail = terminal_attribute(raw, parsed)
    if tail and tail[0] in (0x65, 0x68, 0x70) and tail[0] in values:
        raise ValueError('Duplicate MESSAGE attribute')
    problems = {}
    try:
        fields['ConnectedFlag'] = connected_flag(values, tail, parsed)
    except ValueError as exc:
        problems['ConnectedFlag'] = str(exc)
    for key,name in ((0x65,'LocalElement'),(0x70,'DestinationTag')):
        try:
            complete = values.get(key)
            if complete is None and tail and tail[0] == key and tail[1] == 0:
                complete = tail[2]
            if complete is not None:
                value = operand(cursor, owner, complete)
                if (value is not None and encoder is not None
                        and any(values[1][_BUFFER_OFFSETS[key]:_BUFFER_OFFSETS[key] + 8])
                        and _ADDRESS_TOKENS.fullmatch(complete[:-4].decode('utf-16-le'))):
                    try:
                        value = addressed_operand(cursor, owner, key, complete[:-4], values[1], encoder)
                    except UnknownBufferLayout:
                        pass  # The terminated text and scoped object/member identities are complete.
            elif tail and tail[0] == key and tail[1] == 4:
                value = addressed_operand(cursor, owner, key, tail[2], values[1], encoder)
            else:
                raise ValueError('Attribute unavailable in selected input layout')
            if value is not None:
                fields[name] = value
        except (ValueError, EOFError, struct.error) as exc:
            problems[name] = str(exc)
    try:
        fields['ConnectionPath'] = route(values[1],modules)
    except ValueError as exc:
        problems['ConnectionPath'] = str(exc)
    flag = fields.get('ConnectedFlag')
    cache = values[1][1]  # Byte 1 of the validated 354-byte v7 metadata.
    if flag == '1' and cache in (0, 2):
        fields['CacheConnections'] = 'TRUE' if cache == 2 else 'FALSE'
    elif flag is not None and cache != 2:
        problems['CacheConnections'] = 'Unverified cache encoding for this MESSAGE connection state'
    # Studio omits CacheConnections for the verified unconnected state.
    try:
        fields['LargePacketUsage'] = packet_usage(raw, parsed, values, fields.get('CacheConnections'))
    except ValueError as exc:
        problems['LargePacketUsage'] = str(exc)
    return dict(object_id=oid, descriptor_id=dest, verified_fields=fields, unresolved_fields=problems)


def attach_preview(cursor, tag, modules, encoder):
    from xml.sax.saxutils import quoteattr
    from acd.l5x.elements import _XML_ILLEGAL_RE
    try:
        evidence = inspect_message(cursor, tag, modules, encoder)
        fields = evidence['verified_fields']
        if any(_XML_ILLEGAL_RE.search(v) for v in fields.values()):
            raise ValueError('MESSAGE parameter contains an invalid XML character')
        attrs = ' '.join(f'{name}={quoteattr(value)}' for name, value in fields.items())
        tag._value_xml = f'<Data Format="Message"><MessageParameters {attrs}/></Data>'
        problems = evidence['unresolved_fields']
        tag._value_problem = ('Partial MESSAGE parameters; unverified: MessageType, '
                              'CommTypeCode, LocalIndex')
        for name, reason in problems.items():
            tag._value_problem += f'; {name}: {reason}'
    except (ValueError, EOFError, struct.error) as exc:
        tag._value_problem = str(exc)
