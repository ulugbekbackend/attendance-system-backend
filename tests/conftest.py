import pytest


@pytest.fixture(autouse=True)
def _media_root(settings, tmp_path):
    # Testlar haqiqiy media/ papkasiga fayl yozmasin.
    settings.MEDIA_ROOT = tmp_path / "media"
