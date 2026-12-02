"""Verified module electronic-key masks; unknown masks stay unresolved."""
import struct


def electronic_keying(attribute, revision=None):
    if len(attribute) < 12:
        raise ValueError('Truncated module electronic-key mask')
    mask = struct.unpack_from('<H', attribute, 10)[0]
    if mask not in (0, 0x1f):
        raise ValueError('Unsupported module electronic-key mask')
    if mask == 0:
        return 'Disabled'
    major = attribute[8]
    if major & 0x80:
        return 'CompatibleModule'
    if major and (revision, len(attribute)) in ((166, 946), (169, 950)):
        return 'ExactMatch'
    raise ValueError('Unverified clear compatibility flag in module key')
