"""Two interchangeable engines behind one function: message in, proposal out."""
from __future__ import annotations

from typing import Callable

import rules_engine
from sorting import Message, Order, Sorting

NAMES = ["rules", "claude"]
Sort = Callable[..., Sorting]


class Unavailable(Exception):
    """The engine cannot answer for now. The rules take over, and the message waits for nobody."""


def load(name: str) -> Sort:
    if name == "rules":
        return rules_engine.sort
    import claude_engine  # only here: the rules work without the AI library

    return claude_engine.connect()


def sort_or_fall_back(sort: Sort, message: Message, order: Order | None) -> tuple[Sorting, str]:
    """The proposal, and the engine that really made it."""
    if sort is rules_engine.sort:
        return sort(message, order), "rules"
    try:
        return sort(message, order), "claude"
    except Unavailable:
        return rules_engine.sort(message, order), "rules"
