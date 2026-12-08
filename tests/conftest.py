# Vaanam (c) 2026 Varun Marimuthu - free for personal, non-commercial use (PolyForm Noncommercial 1.0.0, see LICENSE).
import pytest

from wildsort import previewcache


@pytest.fixture(autouse=True)
def _private_preview_cache(tmp_path_factory):
    """Every test gets its own empty preview cache (never the real user_data folder)."""
    previewcache._state["dir"] = str(tmp_path_factory.mktemp("previewcache"))
    previewcache._state["enabled"] = True
    yield
    previewcache._state["dir"] = None
