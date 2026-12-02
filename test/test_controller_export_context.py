from types import SimpleNamespace as N
from xml.etree import ElementTree as ET

from acd.l5x.controller_fields import apply_quick_settings


def sample(major):
    root = N(name='Local', parent_module='Local', vendor=1, product_type=14, product_code=168,
             major=major, minor=3)
    controller = N(name='C', major_rev=str(major), modules=[root], _metadata_problems=[],
                   auto_diags_enabled='false', web_server_enabled='false')
    quick = ET.fromstring(f'<Q Name="C"><DeviceIdentity VendorID="1" ProductType="14" ProductCode="168" '
                          f'MajorRevision="{major}" MinorRevision="3"/><RSSecurity SecureID="0" '
                          'SecurityAuthorityURI="" SecondarySecurityAuthorityURI="" '
                          'SecurityAuthorityGUID="" SecondarySecurityAuthorityGUID=""/></Q>')
    ET.SubElement(quick, 'SWVersion', String='RSLogix 5000 v' + ('32.05' if major == 32 else '34.01'))
    return quick, controller


def test_old_offline_project_omits_later_release_settings_and_exports_explicit_unsecured_code():
    q, c = sample(32)
    apply_quick_settings(q, c, '32.05')
    assert (c.auto_diags_enabled, c.web_server_enabled, c._security_code) == (None, None, '0')
    q, c = sample(34)
    apply_quick_settings(q, c, '34.01')
    assert c.auto_diags_enabled == c.web_server_enabled == 'false'


def test_unknown_authority_or_mismatched_controller_never_becomes_code_zero():
    for mutation in ('code', 'uri', 'missing', 'duplicate', 'root'):
        q, c = sample(34)
        s = q.find('RSSecurity')
        if mutation == 'code':
            s.set('SecureID', '1234567890')
        elif mutation == 'uri':
            s.set('SecurityAuthorityURI', 'example')
        elif mutation == 'missing':
            del s.attrib['SecurityAuthorityGUID']
        elif mutation == 'duplicate':
            ET.SubElement(q, 'RSSecurity')
        else:
            q.set('Name', 'Other')
        apply_quick_settings(q, c, '34.01')
        assert not hasattr(c, '_security_code')
