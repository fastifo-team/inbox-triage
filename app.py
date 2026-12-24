"""A shared mailbox that sorts itself, and drafts replies for a person to approve.

    python3 app.py                      start, then open http://127.0.0.1:8000
    python3 app.py import FOLDER        read the .eml files of a folder
    python3 app.py --engine claude      let Claude sort and draft (see the README)
"""
from __future__ import annotations

import argparse
import functools
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Callable

import demo
import engines
import evaluate
import i18n
import pages
import rules_engine
import triage
import web
from sorting import TOPICS
from texts import TEXTS

HERE = Path(__file__).resolve().parent


def make_app(
    folder: Path, secret: bytes, sort: engines.Sort = rules_engine.sort, clock: Callable[[], datetime] = datetime.now
) -> web.App:
    """Build the application. The tests give it an empty folder, a stand-in engine and a clock that does not move."""
    app = web.App(secret, HERE / "static")
    database, outbox = folder / "messages.db", folder / "outbox"

    def page(view: Callable) -> Callable:
        """Give the view a database connection and the visit in progress."""

        def run(req: web.Request, **values):
            conn = triage.connect(database)
            try:
                if req.method in ("GET", "HEAD"):
                    conn.execute("BEGIN")  # everything on a page is read at the same instant, whatever the others are doing
                ctx = pages.Context(req, conn, i18n.Language(TEXTS, i18n.choose(req)), clock())
                if "id" in values:
                    row = triage.get(conn, values.pop("id"))
                    if row is None:
                        raise web.HTTPError(404, ctx.t("error.unknown"))
                    values["row"] = row
                return view(ctx, **values)
            finally:
                conn.close()

        return run

    app.on_error = lambda req, status, text: page(lambda ctx: pages.error(ctx, status, text))(req)

    def chosen_topic(value: str) -> str:
        return value if value in TOPICS else ""

    def next_message(ctx, topic: str) -> web.Response:
        rows = triage.waiting(ctx.conn, topic)
        return web.redirect(web.with_query(f"/messages/{rows[0]['id']}" if rows else "/", topic=topic))

    @app.get("/")
    @page
    def inbox(ctx):
        topic = chosen_topic(ctx.req.query.get("topic", ""))
        rows = triage.waiting(ctx.conn, topic)
        return pages.mailbox(ctx, rows, rows[0] if rows else None, topic)

    @app.get("/done")
    @page
    def done(ctx):
        rows = triage.handled(ctx.conn)
        return pages.mailbox(ctx, rows, rows[0] if rows else None)

    @app.get("/messages/{id:int}")
    @page
    def show(ctx, row):
        topic = chosen_topic(ctx.req.query.get("topic", ""))
        rows = triage.waiting(ctx.conn, topic) if row["status"] == "open" else triage.handled(ctx.conn)
        return pages.mailbox(ctx, rows, row, topic, opened=True)

    @app.post("/messages/{id:int}/sort")
    @page
    def sort_by_hand(ctx, row):
        form, topic = ctx.req.form, chosen_topic(ctx.req.form.get("from", ""))
        try:
            triage.correct(ctx.conn, row["id"], form.get("topic", ""), form.get("urgency", ""), form.get("typed"))
        except ValueError:
            raise web.HTTPError(400) from None
        except triage.TooLate:
            ctx.req.session["said"] = {"what": "said.too_late", "id": row["id"]}
        # The message may have left the topic being looked at: then show them all.
        topic = topic if topic == form.get("topic") else ""
        return web.redirect(web.with_query(f"/messages/{row['id']}", topic=topic) + "#sorting")  # a phone stays there

    @app.post("/messages/{id:int}/answer")
    @page
    def answer(ctx, row):
        form, topic = ctx.req.form, chosen_topic(ctx.req.form.get("from", ""))
        text = form.get("reply", "").replace("\r\n", "\n").strip()[:5000]
        said = "said.closed" if form.get("close") else "said.answered"
        if not form.get("close") and not (text and row["email"]):
            rows = triage.waiting(ctx.conn, topic)
            return web.Response(pages.mailbox(ctx, rows, row, topic, opened=True, problem="reply.empty"), 422)
        try:
            if form.get("close"):
                triage.close(ctx.conn, row["id"], ctx.now)
            else:
                triage.answer(ctx.conn, row["id"], text, outbox, ctx.now)
        except triage.TooLate:
            said = "said.too_late"
        ctx.req.session["said"] = {"what": said, "id": row["id"]}
        return next_message(ctx, topic)

    @app.post("/messages/{id:int}/take-back")
    @page
    def take_back(ctx, row):
        try:
            triage.take_back(ctx.conn, row["id"], outbox)
        except triage.TooLate:
            ctx.req.session["said"] = {"what": "said.gone", "id": row["id"]}
        return web.redirect(f"/messages/{row['id']}")

    @app.get("/new")
    @page
    def new(ctx):
        return pages.new_page(ctx, {})

    @app.post("/new")
    @page
    def receive(ctx):
        typed = {key: ctx.req.form.get(key, "").strip()[:size] for key, size in
                 (("name", 80), ("subject", 150), ("body", 5000))}
        if not all(typed.values()):
            return web.Response(pages.new_page(ctx, typed, "new.missing"), 422)
        line = {key: " ".join(typed[key].split()) for key in ("name", "subject")}
        number = f"test-{ctx.now.timestamp()}"
        raw = demo.compose(line["name"], line["subject"], typed["body"], ctx.now.astimezone(), number)
        message_id = triage.receive(ctx.conn, raw, sort)
        return web.redirect(f"/messages/{message_id}" if message_id else "/")

    @app.get("/quality")
    @page
    def quality(ctx):
        return pages.quality(ctx, _rules_figures())

    return app


@functools.cache
def _rules_figures() -> list[evaluate.Result]:
    return [evaluate.measure(name, rules_engine.sort) for name in evaluate.SETS]


def open_folder(folder: Path, now: datetime, sort: engines.Sort = rules_engine.sort) -> None:
    """Create the database, and the invented mailbox the first time."""
    folder.mkdir(parents=True, exist_ok=True)
    with closing(triage.connect(folder / "messages.db")) as conn:
        triage.create_tables(conn)
        with triage.transaction(conn):  # interrupted in the middle, it starts again from nothing
            if not conn.execute("SELECT 1 FROM orders").fetchone():
                demo.fill(conn, now, sort, folder / "outbox")


def import_folder(conn, source: Path, sort: engines.Sort) -> tuple[int, list[str]]:
    """Read every .eml file. One that cannot be read is named, and does not stop the others."""
    added, unreadable = 0, []
    for path in sorted(source.glob("*.eml"), key=lambda path: path.name.lower()):  # the same order on every system
        try:
            added += triage.receive(conn, path.read_bytes(), sort) is not None
        except (ValueError, LookupError, OSError) as problem:
            unreadable.append(f"{path.name}: {problem}")
    return added, unreadable


def main() -> None:
    parser = argparse.ArgumentParser(description="A shared mailbox that sorts itself.")
    parser.add_argument("command", nargs="?", choices=["serve", "import"], default="serve")
    parser.add_argument("source", nargs="?", type=Path, help="folder of .eml files, for import")
    parser.add_argument("--engine", choices=engines.NAMES, default="rules")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--data", type=Path, default=HERE / "data", help="folder of the database and of the outbox")
    options = parser.parse_args()
    if options.command == "import" and not (options.source and options.source.is_dir()):
        parser.error("import needs a folder of .eml files")
    sort = engines.load(options.engine)
    open_folder(options.data, datetime.now(), sort)
    if options.command == "import":
        conn = triage.connect(options.data / "messages.db")
        added, unreadable = import_folder(conn, options.source, sort)
        print(f"{added} new message{'' if added == 1 else 's'}.", *(f"Unreadable: {name}" for name in unreadable), sep="\n")
        conn.close()
        return
    web.serve(make_app(options.data, web.load_secret(options.data / "secret.key"), sort), options.port)


if __name__ == "__main__":
    main()
