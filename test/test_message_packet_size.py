import struct
from xml.etree import ElementTree as ET

import pytest

from acd.api import ConvertAcdToL5x
from test_message_buffer_addresses import message_project


@pytest.mark.parametrize("layout", [None, "complete-counted"])
def test_export_message_packet_size(tmp_path, layout):
    connected = (1, b"\x00", 2, False)
    states = {
        "Producer": connected,
        "Consumer": connected,
        "Member": (2, b"\x02", 2, True),
        "OlderShort": (1, b"\x00", 0, False),
        "Whole": (2, b"\x02", 2, False),
        "BadAddress": connected,
        "BadIdentity": connected,
        "BadMemberOffset": connected,
        "OutsideArray": connected,
    }

    def set_packet_size(name, attributes):
        if name not in states:
            return
        key, metadata = attributes[0]
        assert key == 1
        size = 502 if name in ("Producer", "Member") else 4002
        if name == "BadIdentity":
            size = 503
        struct.pack_into("<H", metadata, 280, size)
        if name == "BadAddress":
            attributes[0] = (key, metadata[:281])  # Only the low byte is present.
        elif name == "BadMemberOffset":
            attributes.pop(0)
        elif name == "OutsideArray":
            # The separate service selector contradicts the metadata.
            index = next(i for i, (key, _) in enumerate(attributes) if key == 0x66)
            attributes[index] = (0x66, b"\x01\x00")

    acd = message_project(tmp_path, states, edit_attributes=set_packet_size)
    output = tmp_path / "preview.L5X"
    options = {"rx_attribute_layout": layout} if layout else {}
    result = ConvertAcdToL5x(acd, output, **options).extract()
    assert not result.complete
    controller = ET.parse(output).find("Controller")
    reasons = {d["owner"]: d["reason"] for d in result.diagnostics if d["code"] == "tag-value"}
    expected = {"Producer": "false", "Consumer": "true", "Member": "false"}
    for name in states:
        node = controller.find(f"Tags/Tag[@Name='{name}']/Data/MessageParameters")
        assert (None if node is None else node.get("LargePacketUsage")) == expected.get(name)
        reason = reasons[controller.get("Name") + "/" + name]
        if name in ("BadAddress", "BadMemberOffset"):
            assert "Unsupported MESSAGE attribute layout" in reason
        else:
            assert ("LargePacketUsage" in reason) == (name not in expected)
        if name == "Member":
            assert node.get("ConnectedFlag") == ("2" if layout else None)
