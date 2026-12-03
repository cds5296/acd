"""Read a padded default instance only with a separately established layout size."""
import struct
from collections import defaultdict

from acd.database.dbextract import DbExtract
from acd.record.attribute_bounds import complete_attributes


def value_in_frame(body, stored, size):
    if len(body) < 230 or size <= 0 or body[12:16] != bytes(4):
        return None
    payload = body[148:]
    if not stored or not payload.startswith(stored) or struct.unpack_from('<HH', payload, 8) != (38, 0x6a):
        return None
    declared = struct.unpack_from('<I', body)[0]
    values = []
    for end in (declared, declared + 4):
        if end < 230 or end >= len(body) or any(value != 0xff for value in body[end:]):
            continue
        try:
            bounded = complete_attributes(body[148:end])
        except ValueError:
            continue
        if bounded is None or bounded[0] != end - 148:
            continue
        fields = bounded[1]
        if ([(key,len(value)) for key,value in fields] ==
                [(1,288), (0x64,16), (0x65,2), (0x66,size)]):
            values.append(fields[-1][1])
    return values[0] if len(values) == 1 else None


def recover(path, claims, *, read_value=value_in_frame):
    records = defaultdict(list)
    for record in DbExtract(str(path)).read().records.record:
        if record.identifier not in (0xfafa, 0xfdfd):
            continue
        body = record.record.record_buffer
        if len(body) < 20:
            continue
        legacy_id, modern_id = struct.unpack_from('<II', body, 12)
        oid = legacy_id or modern_id
        owners = claims.get(oid, ())
        if len(owners) == 1:
            _, _, stored, size = owners[0]
            candidate = read_value(body, stored, size) if not legacy_id and record.identifier == 0xfafa else None
            records[oid].append(candidate)
    for oid, candidates in records.items():
        if len(candidates) == 1 and candidates[0] is not None:
            name, tag_oid, _, _ = claims[oid][0]
            yield name, tag_oid, candidates[0]
