from __future__ import annotations

import os
import shlex
import sys
import typing as t
from abc import ABC, abstractmethod
from pathlib import Path
from textwrap import dedent

from typing_extensions import override

from clypi import _colors
from clypi._cli import arg_parser

if t.TYPE_CHECKING:
    from clypi._cli.main import Command

_CLYPI_CURRENT_ARGS = "_CLYPI_CURRENT_ARGS"


class AutocompleteInstaller(ABC):
    """
    The basic idea for autocomplete with clypi is that we'll configure
    the shell to call the users' CLI with whatever the user has typed so far. Then,
    we will try to parse as much as we can from what the user gave us, and when we can't
    anymore we just list the options the user has. At that point, we will have traversed
    enough into the right subcommand the user wants to autocomplete
    """

    shell: t.ClassVar[str]

    def __init__(self, command: type[Command]) -> None:
        self.name = command.prog()
        self._options = list(command.options().values())
        self._subcommands = list(command.subcommands().values())

    @abstractmethod
    def path(self) -> Path: ...

    @abstractmethod
    def script(self) -> str: ...

    def list_arguments(self) -> None:
        sys.stdout.write(
            "\n".join(
                [
                    *[s.prog() for s in self._subcommands if s],
                    *[p.display_name for p in self._options],
                ]
            ),
        )
        sys.stdout.flush()
        sys.exit(0)

    @property
    def gen_args(self) -> str:
        # We use get_current_args to pass in what the user has typed so far
        get_current_args = f"{_CLYPI_CURRENT_ARGS}=(commandline -cp)"
        return f"env {get_current_args} {self.name}"

    def is_installed(self) -> bool:
        p = self.path()
        if not p.is_file():
            return False
        try:
            return p.read_text() == self.script()
        except OSError:
            return False

    def install(self, *, exit_after: bool = True) -> None:
        p = self.path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w") as f:
            f.write(self.script())
        self.post_install(p)
        if not exit_after:
            return
        _colors.cprint(
            f"Successfully installed autocomplete for {self.shell}",
            fg="green",
            bold=True,
        )
        _colors.cprint(f"  󰘍 {self.path()}")
        sys.exit(0)

    def post_install(self, _path: Path):
        del _path
        return None


class FishInstaller(AutocompleteInstaller):
    shell = "fish"

    @override
    def path(self) -> Path:
        return Path.home() / ".config" / "fish" / "completions" / f"{self.name}.fish"

    @override
    def script(self) -> str:
        return f'complete -c {self.name} --no-files -a "({self.gen_args})" -n "{self.gen_args}"'


class BashInstaller(AutocompleteInstaller):
    shell = "bash"

    @override
    def path(self) -> Path:
        base = Path.home() / ".bash_completion.d"
        return base / self.name

    @override
    def post_install(self, path: Path):
        bashrc = Path.home() / ".bashrc"
        bashrc.parent.mkdir(parents=True, exist_ok=True)
        with open(bashrc, "a+") as f:
            bashrc_text = bashrc.read_text() if bashrc.exists() else ""
            if str(path) in bashrc_text:
                return

            f.write(f"\nsource '{path}'\n")

    @override
    def script(self) -> str:
        return dedent(
            """
            _complete_%(name)s() {
                _script_commands=$(env %(env_var)s="${COMP_WORDS[*]}" $1)
                local cur="${COMP_WORDS[COMP_CWORD]}"
                COMPREPLY=( $(compgen -W "${_script_commands}" -- ${cur}) )
            }

            complete -o default -F _complete_%(name)s %(name)s
            """
            % dict(name=self.name, env_var=_CLYPI_CURRENT_ARGS)
        ).strip()


class ZshInstaller(AutocompleteInstaller):
    shell = "zsh"

    @override
    def path(self) -> Path:
        return Path.home() / ".zfunc" / f"_{self.name}"

    @override
    def post_install(self, _path: Path):
        del _path
        autoload_comp = "fpath+=~/.zfunc; autoload -Uz compinit; compinit"
        zshrc = Path.home() / ".zshrc"
        zshrc.parent.mkdir(parents=True, exist_ok=True)
        zshrc_text = zshrc.read_text() if zshrc.exists() else ""
        if autoload_comp in zshrc_text:
            return
        with open(zshrc, "a+") as f:
            f.write(f"\n{autoload_comp}\n")

    @override
    def script(self) -> str:
        return dedent(
            """
            #compdef %(name)s

            _complete_%(name)s() {
              IFS=$'\\n' completions=( $(env %(env_var)s="${words[1,$CURRENT]}" %(name)s) )

              local -a filtered
              for item in "${completions[@]}"; do
                if [[ $item == ${words[$CURRENT]}* ]]; then
                  filtered+=("$item")
                fi
              done
              compadd -U -V unsorted -a filtered
            }

            compdef _complete_%(name)s %(name)s
            """
            % dict(name=self.name, env_var=_CLYPI_CURRENT_ARGS)
        ).strip()


def get_installer(command: type[Command]) -> AutocompleteInstaller | None:
    shell = Path(os.environ.get("SHELL", "")).name
    if shell == "fish":
        return FishInstaller(command)
    if shell == "bash":
        return BashInstaller(command)
    if shell == "zsh":
        return ZshInstaller(command)
    return None


def get_autocomplete_args() -> list[str] | None:
    if args := os.environ.get(_CLYPI_CURRENT_ARGS):
        return shlex.split(args)[1:]
    return None


def list_arguments(command: type[Command]):
    installer = get_installer(command)
    if installer is not None:
        installer.list_arguments()


def requested_autocomplete_install(args: t.Sequence[str]) -> bool:
    if not args:
        return False
    parsed = arg_parser.parse_as_attr(args[-1])
    return parsed.is_long_opt() and parsed.value == "install_autocomplete"


def install_autocomplete(command: type[Command]):
    installer = get_installer(command)
    if installer is None:
        raise ValueError("Autocomplete is not supported for the current shell")
    installer.install()


def ensure_installed(command: type[Command]) -> bool:
    installer = get_installer(command)
    if installer is None or installer.is_installed():
        return False
    try:
        installer.install(exit_after=False)
    except OSError:
        return False
    return True
