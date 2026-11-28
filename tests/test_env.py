from __future__ import annotations

import os
from pathlib import Path

import pytest

from self_portrait.env import load_env


class TestLoadEnv:
    def test_loads_names_without_overwriting(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """New variables load; ones already set in the environment win."""
        monkeypatch.setenv("SP_TEST_SET", "from-shell")
        monkeypatch.delenv("SP_TEST_NEW", raising=False)
        f = tmp_path / ".env"
        f.write_text('# comment\nexport SP_TEST_NEW="abc"\nSP_TEST_SET=from-file\nEMPTY=\n')
        loaded = load_env(f)
        assert loaded == ["SP_TEST_NEW"]
        assert os.environ["SP_TEST_NEW"] == "abc" and os.environ["SP_TEST_SET"] == "from-shell"
        monkeypatch.delenv("SP_TEST_NEW")

    def test_missing_file_is_fine(self, tmp_path: Path) -> None:
        """No .env file means nothing is loaded and nothing fails."""
        assert load_env(tmp_path / ".env") == []
