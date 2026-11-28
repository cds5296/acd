"""Partial modern linked-tag properties from reciprocal controller/module identities."""
import struct

from acd.l5x.elements import ConsumeInfo, ProduceInfo, TagBuilder


def apply_descriptor(tag, routes, producer_ref):
    if len(routes) != 1:
        raise ValueError('Missing or ambiguous linked-tag connection descriptor')
    module_oid, module_name, data = routes[0]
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
        tag.consume_info = ConsumeInfo(tag.name, module_name, remote, None, interval, state)
        tag.tag_type = 'Consumed'
        return 'RemoteInstance and additional consumer settings are not fully decoded'
    if kind not in (10, 31) or producer_ref != 0xffffffff:
        raise ValueError('Invalid produced-tag descriptor identity')
    rp = [None] * 3
    if kind == 10:
        rp = [TagBuilder._format_rpi(x) for x in struct.unpack_from('<III', data, 774)]
    tag.produce_info = ProduceInfo(tag.name, None, None, None, *rp)
    tag.tag_type = 'Produced'
    if hasattr(tag, '_declared_constant'):
        tag.constant = tag._declared_constant
    return 'Producer limits, event and unicast flags are not fully decoded'
