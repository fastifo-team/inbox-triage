"""The messages and what becomes of them. Everything is kept in one SQLite file."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from email.headerregistry import Address
from email.message import EmailMessage
from pathlib import Path

import rules_engine
from engines import Sort, sort_or_fall_back
from sorting import TOPICS, URGENCIES, Message, Order, order_number, read_email

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY,
    item_en TEXT NOT NULL,
    item_fr TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('making', 'on_the_way', 'delivered')),
    day TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    email_id TEXT NOT NULL UNIQUE,  -- the same e-mail read twice stays one message
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    received_at TEXT NOT NULL,
    order_id INTEGER REFERENCES orders (id),
    engine TEXT NOT NULL,
    proposed_topic TEXT NOT NULL,  -- never changed: this is how mistakes are counted
    proposed_urgency TEXT NOT NULL,
    sure INTEGER NOT NULL,
    topic_words TEXT NOT NULL,
    urgency_words TEXT NOT NULL,
    topic TEXT NOT NULL,
    urgency TEXT NOT NULL,
    checked INTEGER NOT NULL DEFAULT 0,  -- a person has chosen the topic
    draft TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'answered', 'closed')),
    reply TEXT,
    handled_at TEXT
);
"""
SENDER = Address("Orvane", "hello", "orvane.example")


class TooLate(Exception):
    """Someone else has already dealt with this message."""


def connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def create_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(f"BEGIN IMMEDIATE; {SCHEMA} COMMIT;")


@contextmanager
def transaction(conn: sqlite3.Connection):
    """All or nothing, and one writer at a time."""
    if conn.in_transaction:  # part of a larger one
        yield
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def receive(conn: sqlite3.Connection, raw: bytes, sort: Sort = rules_engine.sort) -> int | None:
    """Read an e-mail, sort it and keep it. Gives its number, or None when it was already there."""
    message = read_email(raw)
    if conn.execute("SELECT 1 FROM messages WHERE email_id = ?", (message.id,)).fetchone():
        return None
    order = find_order(conn, order_number(message.text))
    found, engine = sort_or_fall_back(sort, message, order)
    row = conn.execute(
        "INSERT INTO messages (email_id, name, email, subject, body, received_at, order_id, engine, "
        "proposed_topic, proposed_urgency, sure, topic_words, urgency_words, topic, urgency, draft) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (email_id) DO NOTHING RETURNING id",
        (message.id, message.name, message.email, message.subject, message.body,
         message.received_at.isoformat(timespec="seconds"), order and order.id, engine, found.topic, found.urgency,
         found.sure, json.dumps(found.topic_words), json.dumps(found.urgency_words), found.topic, found.urgency,
         found.reply),
    ).fetchone()
    return row["id"] if row else None


def find_order(conn: sqlite3.Connection, number: int | None) -> Order | None:
    row = conn.execute("SELECT * FROM orders WHERE id = ?", (number,)).fetchone()
    if row is None:
        return None
    return Order(row["id"], (row["item_en"], row["item_fr"]), row["state"], date.fromisoformat(row["day"]))


def get(conn: sqlite3.Connection, message_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()


def waiting(conn: sqlite3.Connection, topic: str = "") -> list[sqlite3.Row]:
    """What is left to answer: first what the engine could not sort, then the most urgent, then the oldest."""
    return conn.execute(
        "SELECT * FROM messages WHERE status = 'open' AND ? IN ('', topic) "
        "ORDER BY sure OR checked, CASE urgency WHEN 'today' THEN 0 WHEN 'week' THEN 1 ELSE 2 END, received_at",
        (topic,),
    ).fetchall()


def handled(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM messages WHERE status <> 'open' ORDER BY handled_at DESC LIMIT 200").fetchall()


def corrections(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """The messages a person has sorted again: the first ones to add to samples/known.json."""
    return conn.execute(
        "SELECT * FROM messages WHERE checked AND (NOT sure OR topic <> proposed_topic OR urgency <> proposed_urgency) "
        "ORDER BY received_at DESC LIMIT 200"
    ).fetchall()


def correct(conn: sqlite3.Connection, message_id: int, topic: str, urgency: str, typed: str | None = None) -> None:
    """A person sorts the message. `typed` is the reply being written: it is kept, never replaced by a draft."""
    row = get(conn, message_id)
    if topic not in TOPICS or urgency not in URGENCIES:
        raise ValueError("unknown topic or urgency")
    draft = typed if typed is not None else row["draft"]
    if typed is None and topic != row["topic"]:
        message = Message(row["email_id"], row["name"], row["email"], row["subject"], row["body"], datetime.min)
        draft = rules_engine.draft(message, topic, find_order(conn, row["order_id"]))
    changed = conn.execute(
        "UPDATE messages SET topic = ?, urgency = ?, draft = ?, checked = 1 WHERE id = ? AND status = 'open'",
        (topic, urgency, draft, message_id),
    ).rowcount
    if not changed:
        raise TooLate


def answer(conn: sqlite3.Connection, message_id: int, text: str, outbox: Path, now: datetime) -> Path:
    """Write the reply as an e-mail in the outbox. The mail server picks it up from there."""
    row = get(conn, message_id)
    path = outbox / f"{message_id:05d}.eml"
    with transaction(conn):
        _finish(conn, message_id, "answered", text, now)
        outbox.mkdir(parents=True, exist_ok=True)
        path.write_bytes(compose(row, text).as_bytes())  # if the disk is full, the message stays open
    return path


def close(conn: sqlite3.Connection, message_id: int, now: datetime) -> None:
    _finish(conn, message_id, "closed", None, now)


def take_back(conn: sqlite3.Connection, message_id: int, outbox: Path) -> None:
    """Open a message again. Once the mail server has taken the reply, it is too late."""
    row = get(conn, message_id)
    if row["status"] == "answered":
        try:
            (outbox / f"{message_id:05d}.eml").unlink()
        except FileNotFoundError:
            raise TooLate from None
    conn.execute(
        "UPDATE messages SET status = 'open', draft = COALESCE(reply, draft), reply = NULL, handled_at = NULL WHERE id = ?",
        (message_id,),
    )


def compose(row: sqlite3.Row, text: str) -> EmailMessage:
    mail = EmailMessage()
    mail["From"] = SENDER
    mail["To"] = Address(row["name"], addr_spec=row["email"])
    subject = row["subject"]
    mail["Subject"] = subject if subject.lower().startswith("re:") else f"Re: {subject}"
    if row["email_id"].startswith("<"):
        mail["In-Reply-To"] = mail["References"] = row["email_id"]  # keeps the conversation together
    mail.set_content(text)
    return mail


def _finish(conn: sqlite3.Connection, message_id: int, status: str, reply: str | None, now: datetime) -> None:
    changed = conn.execute(
        "UPDATE messages SET status = ?, reply = ?, handled_at = ? WHERE id = ? AND status = 'open'",
        (status, reply, now.isoformat(timespec="seconds"), message_id),
    ).rowcount
    if not changed:
        raise TooLate
