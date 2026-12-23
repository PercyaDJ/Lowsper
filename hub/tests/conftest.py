import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from aides import Instance


@pytest.fixture
def hub(tmp_path):
    return Instance(tmp_path)


@pytest.fixture
def hub_ia(tmp_path):
    """Fabrique : une instance avec une fausse IA, pour tous les agents sauf demande contraire."""
    from lowsper_hub.config import AGENTS_IA

    return lambda client, **k: Instance(tmp_path, client, **{"ia_agents": frozenset(AGENTS_IA), **k})
