"""Tests for shell completion (`--print-completion`, `completion install`)."""

from __future__ import annotations

from pathlib import Path

import pytest

from dotagents.cli import main
from dotagents.completion import (
    COMPLETION_BLOCK_BEGIN,
    COMPLETION_BLOCK_END,
    COMPLETION_SHELLS,
    completion_status,
    detect_shell,
    handle_print_completion,
    install_completion,
    rc_block,
    rc_file,
    render_completion,
    uninstall_completion,
)


def test_render_bash_registers_completion() -> None:
    script = render_completion("bash")
    assert "complete -F _dotagents_completion dotagents" in script
    assert "COMPREPLY" in script
    for command in ("source", "harness", "build", "export", "completion"):
        assert command in script
    assert "--config-dir" in script
    assert "--rule-style" in script
    assert "--include-tags" in script


def test_render_zsh_has_subcommands() -> None:
    script = render_completion("zsh")
    assert script.startswith("#compdef dotagents")
    for command in ("source", "harness", "build", "export", "completion"):
        assert command in script
    assert "compdef _dotagents dotagents" in script
    assert "--dry-run" in script
    assert "--no-skills" in script


def test_render_rejects_unknown_shell() -> None:
    with pytest.raises(ValueError):
        render_completion("fish")


def test_scripts_load_from_package_data() -> None:
    """Every shell loads a non-empty script ending in a newline."""
    from importlib import resources

    for shell in COMPLETION_SHELLS:
        ref = resources.files("dotagents").joinpath(f"completions/dotagents.{shell}")
        assert ref.is_file(), f"missing package data: completions/dotagents.{shell}"
        text = ref.read_text(encoding="utf-8")
        assert text.strip(), f"empty package data: completions/dotagents.{shell}"
        assert text.endswith("\n")
        assert render_completion(shell) == text


def test_handle_print_completion_absent_returns_none() -> None:
    assert handle_print_completion(["build"]) is None
    assert handle_print_completion([]) is None


def test_handle_print_completion_bad_shell() -> None:
    assert handle_print_completion(["--print-completion", "fish"]) == 2


def test_handle_print_completion_missing_value() -> None:
    assert handle_print_completion(["--print-completion"]) == 2
    assert handle_print_completion(["--print-completion="]) == 2


def test_handle_print_completion_equals_form(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert handle_print_completion(["--print-completion=zsh"]) == 0
    assert "#compdef dotagents" in capsys.readouterr().out


def test_handle_print_completion_only_honors_first_arg(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert handle_print_completion(["build", "x", "--print-completion"]) is None
    assert capsys.readouterr().out == ""


def test_main_print_completion_roundtrip(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--print-completion", "zsh"]) == 0
    assert "#compdef dotagents" in capsys.readouterr().out
    assert main(["--print-completion", "bash"]) == 0
    assert "complete -F _dotagents_completion dotagents" in capsys.readouterr().out
    assert main(["--print-completion", "fish"]) == 2


def _isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point HOME (and away ZDOTDIR) at a temp dir for rc-file tests."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("ZDOTDIR", raising=False)
    return home


def test_rc_block_matches_single_prog() -> None:
    block = rc_block("zsh")
    assert block.startswith(COMPLETION_BLOCK_BEGIN + "\n")
    assert block.endswith(COMPLETION_BLOCK_END + "\n")
    assert 'eval "$(dotagents --print-completion zsh)"' in block
    with pytest.raises(ValueError):
        rc_block("fish")


def test_rc_file_paths_and_zdotdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = _isolated_home(tmp_path, monkeypatch)
    assert rc_file("zsh") == home / ".zshrc"
    assert rc_file("bash") == home / ".bashrc"
    monkeypatch.setenv("ZDOTDIR", str(home / "zdot"))
    assert rc_file("zsh") == home / "zdot" / ".zshrc"
    assert rc_file("bash") == home / ".bashrc"
    with pytest.raises(ValueError):
        rc_file("fish")


def test_detect_shell(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SHELL", "/bin/zsh")
    assert detect_shell() == "zsh"
    monkeypatch.setenv("SHELL", "/usr/local/bin/bash")
    assert detect_shell() == "bash"
    monkeypatch.setenv("SHELL", "/bin/fish")
    assert detect_shell() is None
    monkeypatch.delenv("SHELL", raising=False)
    assert detect_shell() is None


def test_install_creates_rc_with_block(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = _isolated_home(tmp_path, monkeypatch)
    assert install_completion(["zsh"]) == 0
    text = (home / ".zshrc").read_text(encoding="utf-8")
    assert rc_block("zsh") in text


def test_install_is_idempotent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    home = _isolated_home(tmp_path, monkeypatch)
    assert install_completion(["zsh"]) == 0
    first = (home / ".zshrc").read_text(encoding="utf-8")
    assert install_completion(["zsh"]) == 0
    assert "already installed" in capsys.readouterr().out
    assert (home / ".zshrc").read_text(encoding="utf-8") == first


def test_install_adopts_bare_eval_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = _isolated_home(tmp_path, monkeypatch)
    rc = home / ".zshrc"
    rc.write_text('# my config\neval "$(dotagents --print-completion zsh)"\n', encoding="utf-8")
    assert install_completion(["zsh"]) == 0
    text = rc.read_text(encoding="utf-8")
    assert text.count('eval "$(dotagents --print-completion zsh)"') == 1
    assert COMPLETION_BLOCK_BEGIN in text
    assert "# my config" in text


def test_install_replaces_stale_block(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = _isolated_home(tmp_path, monkeypatch)
    rc = home / ".zshrc"
    rc.write_text(
        f"{COMPLETION_BLOCK_BEGIN}\n# ancient\n{COMPLETION_BLOCK_END}\n",
        encoding="utf-8",
    )
    assert install_completion(["zsh"]) == 0
    text = rc.read_text(encoding="utf-8")
    assert "# ancient" not in text
    assert rc_block("zsh") in text
    assert text.count(COMPLETION_BLOCK_BEGIN) == 1


def test_install_dry_run_writes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = _isolated_home(tmp_path, monkeypatch)
    assert install_completion(["zsh"], dry_run=True) == 0
    assert not (home / ".zshrc").exists()


def test_uninstall_removes_block(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = _isolated_home(tmp_path, monkeypatch)
    rc = home / ".zshrc"
    rc.write_text("# keep me\n", encoding="utf-8")
    assert install_completion(["zsh"]) == 0
    assert uninstall_completion(["zsh"]) == 0
    text = rc.read_text(encoding="utf-8")
    assert COMPLETION_BLOCK_BEGIN not in text
    assert "# keep me" in text
    assert (home / ".zshrc.bak").exists()


def test_uninstall_missing_is_noop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _isolated_home(tmp_path, monkeypatch)
    assert uninstall_completion(["zsh"]) == 0


def test_completion_status_reports_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _isolated_home(tmp_path, monkeypatch)
    assert completion_status(["zsh"]) == 0
    assert "zsh: missing" in capsys.readouterr().out
    assert install_completion(["zsh"]) == 0
    assert completion_status(["zsh"]) == 0
    assert "zsh: installed" in capsys.readouterr().out


def test_main_completion_install_end_to_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = _isolated_home(tmp_path, monkeypatch)
    assert main(["completion", "install", "--shell", "zsh"]) == 0
    assert rc_block("zsh") in (home / ".zshrc").read_text(encoding="utf-8")
    assert main(["completion", "status"]) == 0
    assert main(["completion", "uninstall", "--shell", "zsh"]) == 0
    assert COMPLETION_BLOCK_BEGIN not in (home / ".zshrc").read_text(encoding="utf-8")


def test_main_completion_install_detects_current_shell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = _isolated_home(tmp_path, monkeypatch)
    monkeypatch.setenv("SHELL", "/bin/bash")
    assert main(["completion", "install"]) == 0
    assert rc_block("bash") in (home / ".bashrc").read_text(encoding="utf-8")


def test_main_completion_install_unknown_shell_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _isolated_home(tmp_path, monkeypatch)
    monkeypatch.setenv("SHELL", "/bin/fish")
    assert main(["completion", "install"]) == 2
