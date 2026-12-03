"""Partial modern linked-tag properties from reciprocal controller/module identities."""
import struct

from acd.l5x.elements import ConsumeInfo, ProduceInfo, TagBuilder


def apply_descriptor(tag, routes, producer_ref):
    if len(routes) != 1:
        raise ValueError('Missing or ambiguous linked-tag connection descriptor')
    module_oid, module_name, data = routes[0]
    if len(data) not in (793, 797):
        raise ValueError('Unsupported linked connection metadata size')
    kind = struct.unpack_from('<H', data)[0]
    if kind in (9, 30):
        if producer_ref != module_oid:
            raise ValueError('Consumed tag and connection identify different producers')
        size = struct.unpack_from('<H', data, 34)[0]
        # The length-prefixed symbol is followed by a NUL inside the descriptor.
        if not 0 < size < 287 or data[36 + size] != 0:
            raise ValueError('Invalid remote symbol extent')
        remote = data[36:36+size].decode('ascii')
        if any(ord(ch) < 32 for ch in remote):
            raise ValueError('Invalid remote symbol')
        state = {1:'false', 2:'true'}.get(data[323])
        if state is None:
            raise ValueError('Unverified consumed-tag unicast setting')
        interval = TagBuilder._format_rpi(struct.unpack_from('<I', data, 2)[0])
        instance = struct.unpack_from('<H', data, 6)[0]
        from acd.l5x.connection_fields import measured_network_delay
        tag.consume_info = ConsumeInfo(tag.name, module_name, remote, str(instance), interval, state,
                                      measured_network_delay(data))
        tag.tag_type = 'Consumed'
        return 'Consumer descriptor coverage is limited to producer, symbol, instance, RPI and unicast'
    if kind not in (10, 31) or producer_ref not in (None, 0xffffffff):
        raise ValueError('Invalid produced-tag descriptor identity')
    rp = [None] * 3
    if kind == 10:
        rp = [TagBuilder._format_rpi(x) for x in struct.unpack_from('<III', data, 774)]
    # These fields also occur in the legacy producer descriptor. Read the
    # validated modern extent and reject unknown flag encodings.
    send_event = struct.unpack_from('<I', data, 308)[0]
    count = struct.unpack_from('<H', data, 321)[0]
    unicast = data[324]
    if send_event not in (0, 1) or unicast not in (0, 1):
        raise ValueError('Unverified producer event or unicast flag')
    flags = ('false', 'true')
    tag.produce_info = ProduceInfo(tag.name, str(count) if count else None,
                                   flags[send_event], flags[unicast], *rp)
    tag.tag_type = 'Produced'
    if not count:
        return 'Producer descriptor has no verified positive consumer limit'
    return 'Producer settings outside the verified template fields are unresolved'
