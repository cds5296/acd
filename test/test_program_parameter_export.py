from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from acd.api import ConvertAcdToL5x


@pytest.mark.parametrize('options', [{}, {'rx_attribute_layout': 'complete-counted'}])
def test_scoped_parameter_usage_and_shadow_ownership_through_converter(tmp_path, options):
    fixtures = Path(__file__).resolve().parents[1] / 'resources'
    output = tmp_path / 'out.L5X'
    ConvertAcdToL5x(fixtures / 'ACDTestsWithAOI.ACD', output, **options).extract()
    path = ".//Program[@Name='MainProgram']/Tags/Tag"
    wanted = ET.parse(fixtures / 'ACDTestsWithAOI.L5X').findall(path)
    actual = ET.parse(output).findall(path)
    assert [(t.get('Name'), t.attrib) for t in actual if t.get('Usage')] == [
        (t.get('Name'), t.attrib) for t in wanted if t.get('Usage')]
    assert not any(t.get('Name') == '__INTERNAL_MainProgramOutputParameter' for t in actual)
    assert len([t for t in actual if t.get('Name') == 'MainProgramOutputParameter']) == 1
