"""The documents an agent loads stay small, linked and true to the code."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import typer

from pdf2md.cli import app

ROOT = Path(__file__).parent.parent
AGENTS = ROOT / "AGENTS.md"
GOTCHAS = sorted((ROOT / "docs" / "gotchas").glob("*.md"))
SKILL = ROOT / "skills" / "pdf2md" / "SKILL.md"
# It is loaded into every session. It reached 90 KB before the rules moved out.
AGENTS_MAX_BYTES = 12_000


def test_agents_file_stays_loadable_and_links_every_gotcha_file():
    text = AGENTS.read_text()
    assert len(text.encode()) <= AGENTS_MAX_BYTES, "put new rules in docs/gotchas/"
    assert len(GOTCHAS) == 9
    assert [p.name for p in GOTCHAS if f"docs/gotchas/{p.name}" not in text] == []


def test_module_map_names_every_module():
    text = (ROOT / "docs" / "module-map.md").read_text()
    modules = (ROOT / "src" / "pdf2md").rglob("*.py")
    missing = [p.name for p in modules if not p.name.startswith("__") and p.name not in text]
    assert missing == []


@pytest.mark.parametrize("path", [AGENTS, *GOTCHAS], ids=lambda p: p.name)
def test_relative_links_resolve(path):
    prose = re.sub(r"`[^`]*`", "", path.read_text())
    links = re.findall(r"\]\((?!https?://|#)([^)#\s]+)", prose)
    assert [link for link in links if not (path.parent / link).exists()] == []


def test_skill_uses_only_commands_and_flags_that_exist():
    group = typer.main.get_command(app)
    text = SKILL.read_text()
    fenced = "\n".join(re.findall(r"```bash\n(.*?)```", text, re.DOTALL))
    inline = re.findall(r"`(pdf2md [^`]+)`", re.sub(r"```.*?```", "", text, flags=re.DOTALL))
    used = {
        (line.split()[1], flag)
        for line in [*fenced.splitlines(), *inline]
        if line
        for flag in re.findall(r"--[a-z-]+", line) or [None]
    }
    assert {command for command, _ in used} == {"convert", "coverage", "doctor", "find", "unpack"}
    for command, flag in used:
        options = {o for p in group.commands[command].params for o in p.opts}
        assert flag is None or flag in options, f"pdf2md {command} {flag}"
    # The table of extra flags names them without the command.
    convert = {o for p in group.commands["convert"].params for o in p.opts}
    assert set(re.findall(r"^\|.*?\| `(--[a-z-]+)", text, re.MULTILINE)) == {
        "--engine", "--no-formula"
    } <= convert
