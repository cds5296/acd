"""Validate the module identity descriptor before consuming its fields."""
import struct

from acd.record.rx import LegacyRxGeneric, RxGeneric


class ModuleDescriptorError(ValueError):
    pass


def read_module_descriptor(raw):
    try:
        parsed = RxGeneric.from_bytes(raw)
    except (EOFError, ValueError, struct.error) as exc:
        raise ModuleDescriptorError(f'Unreadable module descriptor: {exc}') from exc
    if parsed.cip_type != 0x69:
        raise ModuleDescriptorError('Unexpected object class in module collection')
    attrs = parsed.extended_records
    descriptors = [attr for attr in attrs if attr.attribute_id == 1]

    # The compatibility reader stops before the terminal attribute. Its header
    # and identity fields may still be wholly inside the supplied Rx extent.
    if (not isinstance(parsed, LegacyRxGeneric)
            and getattr(parsed, 'count_record', len(attrs)) == len(attrs) + 1):
        last = 82 + sum(8 + attr.len_value for attr in attrs)
        if last + 4 > len(raw):
            if descriptors:
                raise ModuleDescriptorError('Truncated final module attribute header')
        elif struct.unpack_from('<I', raw, last)[0] == 1:
            if descriptors:
                raise ModuleDescriptorError('Duplicate module descriptor')
            if parsed.record_format_version == 173 and parsed.len_record + 74 == len(raw):
                if last + 8 > len(raw):
                    raise ModuleDescriptorError('Truncated terminal module descriptor header')
                size, = struct.unpack_from('<I', raw, last + 4)
                metadata = bytes(raw[last + 8:])
                if size != 1504 or len(metadata) not in (size, size - 4):
                    raise ModuleDescriptorError('Unsupported terminal module descriptor extent')
                address_length, = struct.unpack_from('<H', metadata, 0x30)
                if 0x32 + address_length > len(metadata):
                    raise ModuleDescriptorError('Module address exceeds bounded descriptor')
                parsed._terminal_module_size = size
                return parsed, metadata
    if len(descriptors) > 1:
        raise ModuleDescriptorError('Duplicate module descriptor')
    if not descriptors:
        raise ModuleDescriptorError('Missing module descriptor')

    descriptor = descriptors[0]
    metadata = bytes(descriptor.value)
    minimum = {166: 946, 173: 1504}.get(parsed.record_format_version, 0x30)
    if len(metadata) < minimum or len(metadata) < getattr(descriptor, 'len_value', len(metadata)):
        raise ModuleDescriptorError('Truncated module descriptor')
    # An explicit counted read includes the final attribute in this list.
    # Expose the same terminal layout identity as the compat prefix path.
    if (parsed.record_format_version == 173 and len(metadata) == 1504
            and len(attrs) == getattr(parsed, 'count_record', None) and attrs[-1] is descriptor):
        parsed._terminal_module_size = len(metadata)
    if parsed.record_format_version == 166 and len(metadata) == 946:
        from acd.l5x.connection_identity import terminal_reference
        parsed._terminal_config_reference = terminal_reference(raw, parsed, attrs) == 0x13e
    return parsed, metadata
