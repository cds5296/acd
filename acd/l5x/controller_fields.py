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


def change_mask(record_class, revision, fields):
    """64-bit ChangesToDetect on two verified controller descriptor layouts."""
    sizes = {99:135,103:136}
    if record_class != 0x8e or len(fields)!=1 or sizes.get(revision)!=len(fields[0]):
        return None
    value = int.from_bytes(fields[0][62:70], 'little')
    digits = f'{value:016x}'
    return '16#' + '_'.join(digits[i:i+4] for i in range(0,16,4))


def matching_root(quick, controller):
    identities = quick.findall('DeviceIdentity')
    if quick.get('Name') != controller.name or len(identities) != 1:
        return None
    identity = tuple(identities[0].get(k) for k in
                     ('VendorID', 'ProductType', 'ProductCode', 'MajorRevision', 'MinorRevision'))
    matches = [m for m in controller.modules if m.name == m.parent_module and
               tuple(str(x) for x in (m.vendor, m.product_type, m.product_code, m.major, m.minor)) == identity]
    return matches[0] if len(matches) == 1 else None


def apply_standard_5580_capabilities(quick, controller):
    from acd.l5x.catalog_numbers import CATALOG_NUMBERS
    root = matching_root(quick, controller)
    if root is None:
        return
    # 1756-L81E through L85E are standard ControlLogix 5580 controllers.
    # Use the original CIP identity, independently of a display catalog override.
    product = CATALOG_NUMBERS.get((root.vendor, root.product_type, root.product_code))
    if product not in ('1756-L81E', '1756-L82E', '1756-L83E', '1756-L84E', '1756-L85E'):
        return
    owners = [*controller.programs, *controller.tasks]
    if any(getattr(owner, 'cls', None) == 'Safety' for owner in owners):
        controller._metadata_problems.append('Safety execution class conflicts with the standard controller identity')
        return
    for owner in owners:
        if getattr(owner, 'cls', None) == 'Standard':
            owner.cls = None
    controller._omit_embedded_ethernet = getattr(controller, '_verified_redundancy_enabled', False)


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
    root = matching_root(quick, controller)
    if root is None:
        controller._metadata_problems.append('QuickInfo controller slot has no unique matching root module')
        return
    root._controller_slot = int(slot)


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


def apply_quick_settings(quick, controller, software_revision):
    if matching_root(quick, controller) is None:
        return
    major = str(software_revision).partition('.')[0]
    # Offline controller configuration of these fields arrived in revision 33.
    versions = quick.findall('SWVersion')
    if (major.isdecimal() and str(controller.major_rev) == major and int(major) < 33 and len(versions) == 1
            and versions[0].get('String') == 'RSLogix 5000 v' + software_revision):
        controller.auto_diags_enabled = None
        controller.web_server_enabled = None
    records = quick.findall('RSSecurity')
    if not records:
        return
    if len(records) == 1:
        row = records[0]
        clear_uri = all(row.get(key) == '' for key in ('SecurityAuthorityURI', 'SecondarySecurityAuthorityURI'))
        empty_ids = ('', '{00000000-0000-0000-0000-000000000000}', '00000000-0000-0000-0000-000000000000')
        clear_ids = all(row.get(key) in empty_ids for key in ('SecurityAuthorityGUID', 'SecondarySecurityAuthorityGUID'))
        if row.get('SecureID') == '0' and clear_uri and clear_ids:
            controller._security_code = '0'
            return
    controller._metadata_problems.append('Unverified or ambiguous RSSecurity authority configuration')
