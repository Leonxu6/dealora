"""Small repairs to text a model wrote, before it is stored or shown."""

from __future__ import annotations

from typing import Any


def real_line_breaks(value: Any) -> Any:
    """Line breaks escaped twice made real: some models write a line break as the two characters
    backslash and n, in tool arguments and in the JSON a helper hands back. Left alone, "\\n" would
    show in her notes, in the workbench and in the emails she writes. Strings inside lists and
    dicts are repaired too; anything else is returned as it is."""
    if isinstance(value, str):
        return value.replace("\\r\\n", "\n").replace("\\n", "\n")
    if isinstance(value, list):
        return [real_line_breaks(item) for item in value]
    if isinstance(value, dict):
        return {key: real_line_breaks(item) for key, item in value.items()}
    return value


def same_letter(a: str | None, b: str | None) -> bool:
    """The same text of a letter, give or take spaces and line breaks."""
    return " ".join((a or "").split()) == " ".join((b or "").split())
