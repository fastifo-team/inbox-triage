"""What does this message want, and how fast? The vocabulary shared by both engines."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from email import message_from_bytes, policy
from email.utils import parseaddr, parsedate_to_datetime
from html import unescape

TOPICS = ["delivery", "repair", "invoice", "quote", "other"]
URGENCIES = ["today", "week", "later"]


@dataclass
class Message:
    id: str
    name: str
    email: str
    subject: str
    body: str
    received_at: datetime

    @property
    def text(self) -> str:
        return f"{self.subject}\n\n{self.body}"


@dataclass
class Order:
    """What the company knows about an order. The replies may quote it, and nothing else."""

    id: int
    item: tuple[str, str]  # in English, in French
    state: str  # making, on_the_way, delivered
    day: date


@dataclass
class Sorting:
    """What an engine proposes. A person has the last word on all of it."""

    topic: str
    urgency: str
    sure: bool
    topic_words: list[str] = field(default_factory=list)  # the passages that explain the topic
    urgency_words: list[str] = field(default_factory=list)  # and the urgency
    reply: str = ""


def read_email(raw: bytes) -> Message:
    """An e-mail as it arrives: accents, encodings, several parts, plain text or HTML."""
    mail = message_from_bytes(raw, policy=policy.default)
    part = mail.get_body(("plain", "html"))
    body = _content(part) if part else ""
    if part and part.get_content_type() == "text/html":
        body = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", "", body)
        body = unescape(re.sub(r"<[^>]+>", "", re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>", "\n", body)))
    body = body.replace("\r\n", "\n")
    body = re.split(r"(?m)^(?:On .+ wrote:|Le .+ a écrit :)\s*$", body)[0]  # the older messages quoted below
    name, email = parseaddr(_line(mail["from"]))
    try:
        received_at = parsedate_to_datetime(mail["date"]).astimezone().replace(tzinfo=None)
    except (TypeError, ValueError):
        received_at = datetime.now()
    return Message(
        id=_line(mail["message-id"]) or hashlib.sha256(raw).hexdigest(),
        name=name or email or "?",
        email=email if "@" in email else "",
        subject=_line(mail["subject"]) or "(…)",
        body=re.sub(r"\n{3,}", "\n\n", body).strip(),
        received_at=received_at,
    )


def _line(value: object) -> str:
    """A header on one line: nobody can add headers of their own to our replies."""
    return " ".join(str(value or "").split())


def _content(part) -> str:
    try:
        return part.get_content()
    except (LookupError, KeyError):  # an encoding that does not exist
        return part.get_payload(decode=True).decode("utf-8", "replace")


def language_of(text: str) -> str:
    """French or English, by counting the small words that only one of them uses."""
    words = re.findall(r"[a-zàâçéèêëîïôûùœ']+", text.lower())
    french = sum(word in {"bonjour", "je", "vous", "le", "la", "les", "une", "est", "et", "pour", "merci", "pas",
                          "mon", "ma", "de", "du", "des", "sur", "que", "votre", "nous"} for word in words)
    english = sum(word in {"hello", "hi", "i", "you", "the", "is", "and", "for", "thanks", "not", "my", "of", "to",
                           "your", "we", "it", "can", "have", "would"} for word in words)
    return "fr" if french > english else "en"


def order_number(text: str) -> int | None:
    found = re.search(r"(?i)\b(?:order|commande)\s*(?:n[o°]\.?|number|numéro|#)?\s*(\d{4,6})\b", text)
    return int(found[1]) if found else None


# ---------------------------------------------------------------- personal data


class Mask:
    """Replaces names, addresses, phone and account numbers before a text leaves the company.

    The originals stay here. `restore` puts them back in the answer.
    """

    PATTERNS = [
        ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]*\w")),
        ("ACCOUNT", re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,4})?\b")),
        # Nine digits or more after + or 0, however they are spaced. A date like 01.12.2026 is not a phone number.
        ("PHONE", re.compile(r"(?<![\w-])(?!\d\d[.-]\d\d[.-]\d{4})(?:\+|0)\d(?:[ .()-]{0,3}\d){7,13}(?!\w)")),
    ]

    def __init__(self, name: str = ""):
        self.originals: dict[str, str] = {}
        self.name = name

    def hide(self, text: str) -> str:
        for kind, pattern in self.PATTERNS:
            text = pattern.sub(lambda found: self._code(kind, found[0]), text)
        words = [self.name, *self.name.split()] if self.name != "?" else []
        for word in sorted({w for w in words if len(w) > 1}, key=len, reverse=True):
            text = re.sub(rf"\b{re.escape(word)}\b", lambda found: self._code("NAME", found[0]), text)
        return text

    def restore(self, text: str) -> str:
        for code, original in self.originals.items():
            text = text.replace(code, original)
        return text

    def _code(self, kind: str, original: str) -> str:
        for code, known in self.originals.items():
            if known == original:
                return code
        code = f"[{kind}_{sum(c.startswith('[' + kind) for c in self.originals) + 1}]"
        self.originals[code] = original
        return code


# ---------------------------------------------------------------- checks on what an engine wrote


def really_there(passages: list[str], text: str) -> list[str]:
    """Keep only the passages that are in the message: an invented reason does not count."""
    plain = " ".join(text.split()).lower()
    return [p.strip() for p in passages if p.strip() and " ".join(p.split()).lower() in plain]


def unknown_numbers(reply: str, *sources: str) -> list[str]:
    """Numbers of the reply that come from nowhere: neither the message nor the order file."""
    known = {n.lstrip("0") for n in re.findall(r"\d+", " ".join(sources))}
    return [n for n in dict.fromkeys(re.findall(r"\d+", reply)) if n.lstrip("0") not in known]
