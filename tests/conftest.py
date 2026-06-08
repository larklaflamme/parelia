import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture
def parelia(tmp_path):
    """A Parelia in simulated time, with shared memory in a temp file."""
    from parelia import config as C
    C.MMAP_PATH = str(tmp_path / "parelia.mmap")
    from run import Parelia
    p = Parelia(seed=1, attach_shared=True, realtime=False)
    yield p
    p.close()


@pytest.fixture
def parelia_nosh():
    """A Parelia with no shared memory (fast, for pure-logic tests)."""
    from run import Parelia
    p = Parelia(seed=1, attach_shared=False, realtime=False)
    yield p
