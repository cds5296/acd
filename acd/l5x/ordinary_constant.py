"""Constant on ordinary, live v63 tag declarations."""
import struct


def ordinary_constant(record, raw, declaration_kind, data_type):
    """Return the declared bool, or None for a different descriptor contract."""
    if (not data_type or data_type == 'MESSAGE' or declaration_kind not in (256, 257)
            or record.record_format_version != 63 or record.cip_type not in (0x68, 0x6B)
            or record.count_record != 3):
        return None
    fields = record.extended_records
    if ([a.attribute_id for a in fields[:2]] != [1, 0x82]
            or len(fields[0].value) != 590 or len(fields[1].value) != 4):
        return None
    # Both readers supply the complete first descriptor. Inspect only the
    # header of the third attribute to distinguish the ordinary declaration.
    end = 82 + sum(8 + a.len_value for a in fields[:2])
    if raw[end:end + 8] != struct.pack('<II', 0x66, 4):
        return None
    flag = fields[0].value[543]
    if flag not in (0, 1):
        raise ValueError('Unknown Constant flag on ordinary tag declaration')
    return ('false', 'true')[flag]
