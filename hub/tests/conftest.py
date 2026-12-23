import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from aides import Instance


@pytest.fixture
def hub(tmp_path):
    return Instance(tmp_path)
