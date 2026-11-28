"""Independently verified controller text and topology fields."""


def description_xml(comments):
    texts = {text.replace('\r\n', '\n') for reference, text in comments
             if reference in ('', '.') and text}
    if len(texts) > 1:
        raise ValueError('Ambiguous controller description')
    if not texts:
        return ''
    text = texts.pop().replace(']]>', ']]]]><![CDATA[>')
    return '<Description><![CDATA[' + text + ']]></Description>'


def topology(raw):
    if raw is None or raw == b'\x00\x00':
        return None
    if raw != b'\x02\x00':
        raise ValueError('Unverified controller Ethernet topology')
    return 'A1/A2: Linear/DLR'


def apply_controller_slot(quick, controller):
    """Attach the chassis slot only to the matching self-parented controller."""
    slots = quick.findall('ControllerSlot')
    if not slots:
        return
    identities = quick.findall('DeviceIdentity')
    slot = slots[0].get('SlotNumber', '')
    if (quick.get('Name') != controller.name or len(slots) != 1 or len(identities) != 1
            or not slot.isascii() or not slot.isdecimal() or len(slot) > 3 or int(slot) >= 255):
        controller._metadata_problems.append('Invalid or ambiguous QuickInfo controller slot')
        return
    identity = tuple(identities[0].get(k) for k in
                     ('VendorID', 'ProductType', 'ProductCode', 'MajorRevision', 'MinorRevision'))
    matches = [m for m in controller.modules if m.name == m.parent_module and
               tuple(str(x) for x in (m.vendor, m.product_type, m.product_code, m.major, m.minor)) == identity]
    if len(matches) != 1:
        controller._metadata_problems.append('QuickInfo controller slot has no unique matching root module')
        return
    matches[0]._controller_slot = int(slot)


def change_mask(record_class, revision, fields):
    """64-bit ChangesToDetect on two verified controller descriptor layouts."""
    sizes = {99:135,103:136}
    if record_class != 0x8e or len(fields)!=1 or sizes.get(revision)!=len(fields[0]):
        return None
    value = int.from_bytes(fields[0][62:70], 'little')
    digits = f'{value:016x}'
    return '16#' + '_'.join(digits[i:i+4] for i in range(0,16,4))


def bounded_text(fields):
    """Strict, little-endian controller strings; a final terminator is optional."""
    if not fields:
        return None
    if len(fields)!=1:
        raise ValueError('Ambiguous controller string')
    value = fields[0].decode('utf-16-le')
    if value.startswith(chr(0xfeff)):
        value = value[1:]
    if value.endswith(chr(0)):
        value = value[:-1]
    if any(ord(ch)<32 or ord(ch) in (0xfffe,0xffff) for ch in value):
        raise ValueError('Invalid character in controller setting')
    return value or None
