"""Text the system itself writes for the boss, in the three languages of the workbench.

Almost everything the boss reads is either written by the employee or worded by the workbench
from codes. What is left is here: the few records the system creates on its own and stores as
text, and the name of the language the employee is told to use with the boss.
"""

from __future__ import annotations

from typing import Any

LANGUAGES = ("zh-hant", "zh", "en")
DEFAULT_LANGUAGE = "zh-hant"

# How the per-turn status note names the language she speaks to the boss in.
BOSS_LANGUAGE = {
    "zh-hant": "繁體中文書面語（香港用詞，不用口語粵語），稱呼「老闆」",
    "zh": "简体中文，称呼「老板」",
    "en": "English (plain business English; address the boss as \"you\")",
}

TEXT: dict[str, dict[str, Any]] = {
    "no_next_step.title": {
        "zh-hant": "{company} 沒有下一步",
        "zh": "{company} 没有下一步",
        "en": "{company} has no next step",
    },
    "no_next_step.detail": {
        "zh-hant": "這家公司正在跟進，但目前沒有任何下一步安排，Dora 經兩次提醒仍未補上。請決定繼續跟進還是結案。",
        "zh": "这家公司正在跟进，但目前没有任何下一步安排，Dora 经两次提醒仍未补上。请决定继续跟进还是结案。",
        "en": "This company is being worked but has no next step, and Dora has not added one after two reminders. "
              "Please decide whether to keep working it or close it.",
    },
    "no_next_step.options": {
        "zh-hant": ["繼續跟進", "結案"],
        "zh": ["继续跟进", "结案"],
        "en": ["Keep working it", "Close it"],
    },
    # The daily review the system keeps on her agenda (stored under its own fixed title).
    "daily_review.title": {
        "zh-hant": "每日復盤",
        "zh": "每日复盘",
        "en": "Daily review",
    },
    "daily_review.note": {
        "zh-hant": "系統每天定時提醒",
        "zh": "系统每天定时提醒",
        "en": "A reminder the system sets every day",
    },
}


def language(value: Any) -> str:
    return value if value in LANGUAGES else DEFAULT_LANGUAGE


def text(key: str, lang: Any, **values: Any) -> Any:
    entry = TEXT[key][language(lang)]
    return entry.format(**values) if isinstance(entry, str) else list(entry)
