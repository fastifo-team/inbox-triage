"""How good is the sorting? Counted on messages whose right answer is known.

    python3 evaluate.py                     the word rules
    python3 evaluate.py --engine claude     the AI: one paid request per message

`known.json` was used to write the rules: it only shows that nothing has been broken since.
`unseen.json` was written afterwards and the rules were never adjusted to it. That is the figure to believe.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

import engines
from sorting import TOPICS, Message, Sorting

SAMPLES = Path(__file__).resolve().parent / "samples"
SETS = ["known", "unseen"]


@dataclass
class Result:
    name: str
    right: int = 0
    by_hand: int = 0  # the engine said it was not sure: a person sorts the message
    wrong: int = 0  # sure of itself, and wrong: the only outcome that costs something
    urgency: int = 0
    by_topic: dict[str, Counter] = field(default_factory=lambda: {topic: Counter() for topic in TOPICS})
    mistakes: list[tuple[str, str, str]] = field(default_factory=list)  # subject, expected, found

    @property
    def total(self) -> int:
        return self.right + self.by_hand + self.wrong


def measure(name: str, sort: Callable[[Message], Sorting]) -> Result:
    result = Result(name)
    for sample in json.loads((SAMPLES / f"{name}.json").read_text(encoding="utf-8")):
        message = Message(sample["subject"], sample["name"], "", sample["subject"], sample["body"], datetime.min)
        found = sort(message)
        outcome = "by_hand" if not found.sure else "right" if found.topic == sample["topic"] else "wrong"
        setattr(result, outcome, getattr(result, outcome) + 1)
        result.by_topic[sample["topic"]][outcome] += 1
        result.urgency += found.urgency == sample["urgency"]
        if outcome == "wrong":
            result.mistakes.append((sample["subject"], sample["topic"], found.topic))
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Measure the sorting on messages whose right answer is known.")
    parser.add_argument("--engine", choices=engines.NAMES, default="rules")
    options = parser.parse_args()
    sort = engines.load(options.engine)
    for name in SETS:
        result = measure(name, sort)
        print(f"\n{name}.json, {result.total} messages")
        print(f"  {'':10}{'right':>7}{'by hand':>9}{'wrong':>7}")
        for topic, counts in result.by_topic.items():
            print(f"  {topic:10}{counts['right']:7}{counts['by_hand']:9}{counts['wrong']:7}")
        print(f"  {'total':10}{result.right:7}{result.by_hand:9}{result.wrong:7}")
        print(f"  urgency right: {result.urgency} of {result.total}")
        for subject, expected, found in result.mistakes:
            print(f"  wrong: “{subject}” is about {expected}, sorted as {found}")


if __name__ == "__main__":
    main()
