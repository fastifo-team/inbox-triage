"""An invented mailbox: sixteen messages from invented customers, and the orders they talk about."""
from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from datetime import date, datetime, timedelta
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path

import triage
from engines import Sort

SAMPLES = Path(__file__).resolve().parent / "samples" / "known.json"
ORDERS = [  # number, item, state, days from today
    (4702, "a reading lamp", "une lampe de lecture", "delivered", -38),
    (4790, "a set of six chairs", "un ensemble de six chaises", "delivered", -14),
    (4806, "a wall shelf", "une étagère murale", "delivered", -21),
    (4811, "a chest of drawers", "une commode", "delivered", -6),
    (4817, "a dining table", "une table de salle à manger", "delivered", -2),
    (4821, "an oak table", "une table en chêne", "on_the_way", 1),
    (4829, "a three-seat sofa", "un canapé trois places", "on_the_way", 1),
    (4833, "a bookcase", "une bibliothèque", "making", 8),
]
MINUTES_AGO = [12, 47, 95, 24, 260, 385, 1180, 1310, 175, 1405, 66, 1490, 2790, 2905, 1620, 8]


def compose(name: str, subject: str, body: str, sent_at: datetime, number: str) -> bytes:
    """A real e-mail, headers and encodings included: the application reads nothing else."""
    plain = unicodedata.normalize("NFKD", name.lower()).encode("ascii", "ignore").decode()
    login = "-".join(re.findall(r"[a-z0-9]+", plain)) or "customer"
    mail = EmailMessage()
    mail["From"] = Address(name, login, "mail.example")
    mail["To"] = triage.SENDER
    mail["Subject"] = subject
    mail["Date"] = format_datetime(sent_at)
    mail["Message-ID"] = f"<{number}@mail.example>"
    mail.set_content(body)
    return mail.as_bytes()


def fill(conn: sqlite3.Connection, now: datetime, sort: Sort, outbox: Path) -> None:
    today = now.date()
    conn.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?)",
                     [(*order[:4], _day(today, order[4])) for order in ORDERS])
    samples = json.loads(SAMPLES.read_text(encoding="utf-8"))
    received = sorted(zip(MINUTES_AGO, samples), key=lambda pair: -pair[0])
    for minutes, sample in received:
        sent_at = now - timedelta(minutes=minutes)
        triage.receive(conn, compose(sample["name"], sample["subject"], sample["body"], sent_at, f"demo-{minutes}"), sort)
    for subject, minutes in (("Horaires pendant les fêtes", 2700), ("VAT number on the invoice", 2650)):
        row = conn.execute("SELECT * FROM messages WHERE subject = ?", (subject,)).fetchone()
        triage.answer(conn, row["id"], row["draft"], outbox, now - timedelta(minutes=minutes))
    row = conn.execute("SELECT id FROM messages WHERE subject = 'Candidature menuisier'").fetchone()
    triage.close(conn, row["id"], now - timedelta(minutes=1330))


def _day(today: date, days: int) -> str:
    return (today + timedelta(days=days)).isoformat()
