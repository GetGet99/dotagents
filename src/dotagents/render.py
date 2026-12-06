"""Markdown rendering for generated rule documents."""

from __future__ import annotations

import re
from collections.abc import Sequence

from dotagents.model import Rule, applies_to

HEADING_RE = re.compile(r"^(?P<hashes>#{1,6})\s+(?P<text>.*)$")


def demote_headings(body: str, levels: int = 2) -> str:
    """Demote markdown headings by ``levels`` so inlined rules nest correctly.

    The rule's own ``# Title`` becomes ``### Title`` under the generated
    ``## <slug>`` section; deeper headings shift accordingly, clamped at
    ``######``. Non-heading lines pass through untouched.
    """

    def _demote(match: re.Match[str]) -> str:
        depth = min(len(match.group("hashes")) + levels, 6)
        return f"{'#' * depth} {match.group('text')}"

    return "\n".join(HEADING_RE.sub(_demote, line) for line in body.splitlines())


def format_globs(globs: tuple[str, ...]) -> str:
    """Render globs as backticked, comma-separated patterns."""
    return ", ".join(f"`{glob}`" for glob in globs)


def render_advertising_block(rule: Rule) -> str:
    """Render the pointer block for a non-always rule."""
    lines: list[str] = [f"## {rule.slug}", ""]
    if rule.description is not None:
        if "\n" in rule.description:
            lines.append("```")
            lines.append(rule.description)
            lines.append("```")
        else:
            lines.append(rule.description)
        lines.append("")
    if rule.globs:
        lines.append(f"Globs: {format_globs(rule.globs)}")
        lines.append("")
        lines.append(
            f"When you touch files matching those globs, read "
            f"`{rule.source_path}` before working in those areas."
        )
    else:
        lines.append(
            f"When you work on the relevant areas, read "
            f"`{rule.source_path}` before working in those areas."
        )
    return "\n".join(lines)


def render_always_block(rule: Rule) -> str:
    """Render an always-apply rule with its full body inlined."""
    lines: list[str] = [f"## {rule.slug}", ""]
    if rule.globs:
        lines.append(f"> Applies to: {format_globs(rule.globs)}")
        lines.append("")
    lines.append(demote_headings(rule.body))
    return "\n".join(lines)


def render_agents_md(
    rules: Sequence[Rule],
    harness_name: str,
    *,
    inline_all: bool = False,
) -> str:
    """Render the full rule document for one harness.

    ``inline_all`` is used by portable exports: it inlines lazy rules instead
    of emitting advertising blocks with absolute source paths.
    """
    applicable = [rule for rule in rules if applies_to(rule, harness_name)]
    lines: list[str] = ["# Rules", ""]
    if not applicable:
        lines.append("No rules apply to this harness.")
        lines.append("")
        return "\n".join(lines)
    for i, rule in enumerate(applicable):
        if i > 0:
            lines.append("")
            lines.append("---")
            lines.append("")
        if inline_all or rule.always_apply:
            lines.append(render_always_block(rule))
        else:
            lines.append(render_advertising_block(rule))
    lines.append("")
    return "\n".join(lines)
