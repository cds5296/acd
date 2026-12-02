"""Physical ports and public properties from a module's controller-scoped profile."""
from dataclasses import dataclass
from ipaddress import IPv4Address
import struct
from xml.etree import ElementTree as ET

from acd.record.rx import RxGeneric


@dataclass(frozen=True)
class Port:
    kind: str
    address: str
    upstream: object
    bus: bool
    size: str


@dataclass(frozen=True)
class ModuleProfile:
    ports: dict
    method: str
    properties: str
    bounded_prefix: bool
    rack_roles: tuple = ()
    catalog_name: str = None


def profile_records(cursor, controller_id):
    rows = cursor.execute(
        "SELECT object_id FROM comps WHERE parent_id=? AND comp_name='RxDataCollection' AND record_type!=512",
        (controller_id,)).fetchall()
    if len(rows) != 1:
        return {}
    records = {}
    for raw, in cursor.execute('SELECT record FROM comps WHERE parent_id=? AND record_type!=512', rows[0]):
        if len(raw) >= 14 and int.from_bytes(raw[10:12], 'little') == 0x6a:
            instance = int.from_bytes(raw[12:14], 'little')
            records[instance] = None if instance in records else raw
    return records


def profile_root(raw, parsed):
    fields = parsed.extended_records
    values = [bytes(a.value) for a in fields if a.attribute_id == 0x66]
    if len(values) == 1:
        value = values[0]
        if value.endswith(bytes(1)):
            value = value[:-1]
        document = b'<Profile>' + value + b'</Profile>'
        return ET.fromstring(document), False, document
    metadata_size = {36: 286, 38: 288}.get(parsed.record_format_version)
    if (values or metadata_size is None or parsed.count_record != 4
            or len(raw) != parsed.len_record + 74
            or [(a.attribute_id, a.len_value) for a in fields] != [(1,metadata_size),(100,16),(101,2)]):
        raise ValueError('Unsupported module profile value extent')
    start = 82 + sum(8 + a.len_value for a in fields)
    data = raw[start + 8:]
    if raw[start:start + 8] != struct.pack('<II', 0x66, len(data) + 4):
        raise ValueError('Unverified module profile value boundary')
    # All child elements must have closed before the observed prefix of the
    # section end tag. No disputed byte is used or supplied to the XML parser.
    end = data.rfind(b'<')
    tail = data[end:]
    if end < 0 or not tail.startswith(b'</'):
        raise ValueError('Incomplete module profile child')
    parser = ET.XMLPullParser(events=('start', 'end'))
    parser.feed(b'<Profile>' + data[:end])
    stack = []
    for event, node in parser.read_events():
        if event == 'start':
            stack.append(node)
        else:
            stack.pop()
    if len(stack) != 2 or stack[0].tag != 'Profile' or stack[1].tag not in ('public', 'in'):
        raise ValueError('Module profile has an unfinished child')
    closing = b'</' + stack[1].tag.encode('ascii') + b'>'
    if not closing.startswith(tail) or not 1 <= len(closing) - len(tail) <= 4:
        raise ValueError('Module profile extent does not end in its section delimiter')
    # Confirm the token really is markup, rather than literal text in an open
    # CDATA section, attribute, entity or comment. These delimiters validate
    # parser state only; every exported child was present before this check.
    parser.feed(closing + b'</Profile>')
    parser.close()
    if list(parser.read_events()) != [('end', stack[1]), ('end', stack[0])]:
        raise ValueError('Unfinished module profile markup')
    document = b'<Profile>' + data[:end] + closing + b'</Profile>'
    return stack[0], True, document


def public_markup(document):
    """Return the original child markup of the validated top-level public section."""
    from xml.parsers import expat
    parser = expat.ParserCreate()
    path = []
    begin = end = None

    def opening(name, attrs):
        nonlocal begin
        path.append(name)
        if path == ['Profile', 'public']:
            # Section attributes are rejected before calling this function.
            begin = document.index(b'>', parser.CurrentByteIndex) + 1

    def closing(name):
        nonlocal end
        if path == ['Profile', 'public']:
            end = parser.CurrentByteIndex
        path.pop()

    parser.StartElementHandler = opening
    parser.EndElementHandler = closing
    parser.Parse(document, True)
    if begin is None:
        return ''
    return document[begin:end].decode('utf-8').replace('\r\n', '\n')


def owned_profile(records, metadata, *, chassis_only=False):
    instance, = struct.unpack_from('<I', metadata, 36)
    raw = records.get(instance)
    if raw is None:
        raise ValueError('Missing or ambiguous module profile instance')
    parsed = RxGeneric.from_bytes(raw)
    if parsed.cip_type != 0x6a or parsed.comment_id != instance:
        raise ValueError('Unexpected module profile identity')
    if chassis_only:
        # The rev-173 descriptor references a rev-38 profile. Its port XML is
        # the third attribute, fully bounded even when compat omits the fourth.
        fields = parsed.extended_records
        if (parsed.record_format_version != 38 or parsed.count_record != 4
                or [(a.attribute_id, a.len_value) for a in fields[:2]] != [(100, 16), (101, 2)]
                or len(fields) not in (3, 4) or fields[2].attribute_id != 0x66):
            raise ValueError('Unsupported chassis port profile layout')
        final = 82 + sum(8 + a.len_value for a in fields[:3])
        if final + 8 > len(raw):
            raise ValueError('Incomplete final chassis profile header')
        key, size = struct.unpack_from('<II', raw, final)
        if key != 1 or len(raw) - final - 8 not in (size, size - 4):
            raise ValueError('Invalid final chassis profile attribute')
    try:
        root, partial, document = profile_root(raw, parsed)
    except ET.ParseError as error:
        raise ValueError('Malformed module profile XML') from error
    sections, public = root.findall('in'), root.findall('public')
    if len(sections) != 1 or len(public) > 1 or any(section.attrib for section in public):
        raise ValueError('Missing or ambiguous module profile sections')
    ports = {}
    seen_ids = set()
    for node in sections[0].findall('Port'):
        pid = int(node.attrib['Id'])
        if pid in seen_ids or pid < 1:
            raise ValueError('Invalid or duplicate physical port ID')
        seen_ids.add(pid)
        kind = node.attrib['Type']
        if chassis_only and kind not in ('ICP', 'Compact'):
            continue
        address = node.get('Addr')
        if address is not None:
            if kind == 'EN':
                IPv4Address(address)
            elif not address.isascii() or not address.isdecimal():
                raise ValueError('Invalid physical slot address')
        direction = node.get('Ups')
        if direction not in (None, 'True', 'False'):
            raise ValueError('Unverified module port direction')
        buses = node.findall('Bus')
        if len(buses) > 1:
            raise ValueError('Duplicate port bus')
        size = buses[0].get('Size') if buses else None
        if size is not None and not (size.isascii() and size.isdecimal()):
            raise ValueError('Invalid configured bus size')
        ports[pid] = Port(kind, address, None if direction is None else direction == 'True', bool(buses), size)
    if chassis_only:
        return ModuleProfile(ports, None, '', False)
    methods = sections[0].findall('CF')
    method = (methods[0].text or '') if methods else None
    if len(methods) > 1 or (method is not None and not (method.isascii() and method.isdecimal())):
        raise ValueError('Invalid module communication method')
    properties = public_markup(document) if public else ''
    rack_roles = []
    for source, role in (('AI', 'InAliasTag'), ('AO', 'OutAliasTag')):
        nodes = sections[0].findall(source)
        if nodes:
            rack_roles.append((role, tuple(x.text if not x.attrib and not len(x) else None for x in nodes)))
    catalog = root.findall('./public/CatNum')
    catalog_name = (catalog[0].text if len(catalog) == 1 and not catalog[0].attrib
                    and not len(catalog[0]) else None)
    return ModuleProfile(ports, method, properties, partial, tuple(rack_roles), catalog_name)


def associate_ports(modules):
    """Identify the unique child port on the source parent's connected transport."""
    index = {}
    for module in modules:
        index[module.name] = None if module.name in index else module
        module._connected_profile_ports = set()
    for module in modules:
        profile = getattr(module, '_physical_profile', None) or getattr(module, '_chassis_profile', None)
        if profile is None or not profile.ports:
            continue
        parent = index.get(module.parent_module)
        parent_profile = getattr(parent, '_physical_profile', None) or getattr(parent, '_chassis_profile', None)
        parent_port = None if not parent_profile else parent_profile.ports.get(module.parent_mod_port_id)
        matching = [i for i, p in profile.ports.items() if parent_port and p.kind == parent_port.kind]
        dirs = {}
        for i, port in profile.ports.items():
            if port.upstream is not None:
                dirs[i] = port.upstream
            elif parent is not module and matching == [i]:
                dirs[i] = True
            else:
                module._profile_problem = 'Physical port direction has no unique parent transport'
                break
        else:
            module._profile_directions = dirs
            if (index[module.name] is module and parent is not None and parent is not module
                    and len(matching) == 1 and dirs[matching[0]]):
                parent._connected_profile_ports.add(module.parent_mod_port_id)


def chassis_port_xml(module):
    """Render only observed chassis ports. Leave other ports to the existing writer."""
    profile = getattr(module, '_chassis_profile', None)
    if profile is None:
        return {}
    directions = getattr(module, '_profile_directions', {})
    result = {}
    for pid, port in profile.ports.items():
        address = '' if port.address is None else f' Address="{port.address}"'
        direction = directions.get(pid, port.upstream)
        upstream = '' if direction is None else f' Upstream="{str(direction).lower()}"'
        opening = f'<Port Id="{pid}"{address} Type="{port.kind}"{upstream}'
        if port.bus:
            size = '' if port.size is None else f' Size="{port.size}"'
            result[pid] = f'{opening}>\n<Bus{size}/>\n</Port>\n'
        else:
            result[pid] = f'{opening}/>\n'
    return result


def physical_xml(module, definitions):
    directions = getattr(module, '_profile_directions', None)
    if directions is None or getattr(module, '_physical_profile', None) is None:
        return None
    known = {pd.port_id: pd for pd in definitions or ()}
    result = []
    for pid, port in module._physical_profile.ports.items():
        if port.kind not in ('EN', '5069', 'PointIO', 'Compact', 'ICP'):
            module._profile_problem = 'Unverified physical port type ' + port.kind
            return None
        kind = 'Ethernet' if port.kind == 'EN' else port.kind
        upstream = directions[pid]
        address = '' if port.address is None else f' Address="{port.address}"'
        opening = f'<Port Id="{pid}"{address} Type="{kind}" Upstream="{str(upstream).lower()}"'
        if port.bus:
            bus = '<Bus/>' if port.size is None else f'<Bus Size="{port.size}"/>'
        elif pid in known and known[pid].port_type == kind:
            bus = module._bus_xml(known[pid], upstream)
        else:
            connected = not upstream and pid in getattr(module, '_connected_profile_ports', ())
            bus = '<Bus/>' if connected else ''
            if not upstream and (not connected or kind != 'Ethernet'):
                module._bus_size_problem = 'Downstream bus metadata is unavailable'
        result.append(opening + ('>\n' + bus + '\n</Port>' if bus else '/>'))
    return '<Ports>\n' + '\n'.join(result) + '\n</Ports>' if result else '<Ports/>'
