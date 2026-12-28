"""Turn Markdown pipe tables into one-line-per-row text for phone messages."""

from __future__ import annotations

import re

_SEPARATOR_CELL = re.compile(r"^:?-{1,}:?$")


def _split_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def _is_separator(line: str, expected_cols: int) -> bool:
    if "|" not in line:
        return False
    cells = _split_row(line)
    return len(cells) == expected_cols and all(_SEPARATOR_CELL.match(c) for c in cells)


def _format_row(headers: list[str], cells: list[str]) -> str:
    parts: list[str] = []
    for idx, value in enumerate(cells):
        if not value:
            continue
        if idx == 0:
            parts.append(value)
            continue
        header = headers[idx] if idx < len(headers) else ""
        if header:
            parts.append(f"{header.lower()}: {value}")
        else:
            parts.append(value)
    return " · ".join(parts)


def tables_to_lines(text: str) -> str:
    """Convert Markdown pipe tables (outside fenced code blocks) into readable lines."""
    lines = text.split("\n")
    out: list[str] = []
    i = 0
    fenced = False

    while i < len(lines):
        line = lines[i]
        if line.lstrip().startswith("```"):
            fenced = not fenced
            out.append(line)
            i += 1
            continue
        if fenced:
            out.append(line)
            i += 1
            continue

        if "|" in line and i + 1 < len(lines):
            headers = _split_row(line)
            if len(headers) >= 2 and _is_separator(lines[i + 1], len(headers)):
                i += 2
                while i < len(lines) and "|" in lines[i] and not lines[i].lstrip().startswith("```"):
                    formatted = _format_row(headers, _split_row(lines[i]))
                    if formatted:
                        out.append(formatted)
                    i += 1
                continue

        out.append(line)
        i += 1

    return "\n".join(out)
