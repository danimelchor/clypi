from pathlib import Path

import pytest

from clypi import Command
from clypi._cli import autocomplete


class Example(Command):
    pass


def test_ensure_installed_for_fish(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SHELL", "/bin/fish")
    monkeypatch.setenv("HOME", str(tmp_path))

    assert autocomplete.ensure_installed(Example)
    assert not autocomplete.ensure_installed(Example)

    completion = tmp_path / ".config" / "fish" / "completions" / "example.fish"
    assert completion.is_file()


def test_unsupported_shell_does_not_install(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SHELL", "/bin/powershell")

    assert not autocomplete.ensure_installed(Example)
