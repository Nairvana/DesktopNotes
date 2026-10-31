"""Shared test configuration: everything runs headless."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.*=false")

import pytest  # noqa: E402

from desktop_notes.i18n import set_language  # noqa: E402
from desktop_notes.services.paths import AppPaths  # noqa: E402
from desktop_notes.services.settings import AppSettings  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_language():
    set_language("en")
    yield
    set_language("en")


@pytest.fixture
def paths(tmp_path):
    app_paths = AppPaths(tmp_path / "data")
    app_paths.ensure()
    return app_paths


@pytest.fixture
def settings(paths):
    return AppSettings(paths.settings_file)
