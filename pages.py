"""The HTML of every page. Texts come from texts.py, values are escaped by web.tpl."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime

import triage
from evaluate import Result
from i18n import LANGUAGES, Language
from sorting import TOPICS, URGENCIES, order_number, unknown_numbers
from web import Request, Safe, esc, tpl, with_query

ICONS = {
    "back": '<path d="M15 5l-7 7 7 7"/>',
    "pen": '<path d="M4 20l1-4L16 5l3 3L8 19zM14 7l3 3"/>',
    "box": '<path d="M4 8l8-4 8 4v8l-8 4-8-4zM4 8l8 4 8-4M12 12v8"/>',
    "alert": '<path d="M12 4L2.5 20h19zM12 10v4M12 17v.01"/>',
}


@dataclass
class Context:
    """What every page needs to know about the visit in progress."""

    req: Request
    conn: object
    t: Language
    now: datetime


def icon(name: str) -> Safe:
    return Safe(f'<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">{ICONS[name]}</svg>')


def csrf(ctx: Context) -> Safe:
    return tpl('<input type="hidden" name="_csrf" value="{v}">', v=ctx.req.csrf_token())


def layout(ctx: Context, title: str, body: Safe, current: str = "", wide: bool = False) -> Safe:
    t = ctx.t
    waiting = len(triage.waiting(ctx.conn))
    links = [
        tpl('<a href="{h}"{c}>{l}{n}</a>', h=href, l=t(key), c=Safe(' aria-current="page"') if key == current else "",
            n=tpl(" <b>{n}</b>", n=waiting) if key == "nav.open" and waiting else "")
        for href, key in (("/", "nav.open"), ("/done", "nav.done"), ("/quality", "nav.quality"))
    ]
    languages = [
        tpl('<a href="{h}" lang="{c}" title="{n}"{a}>{u}</a>', h=with_query(ctx.req.path, lang=code), c=code,
            n=name, u=code.upper(), a=Safe(' aria-current="true"') if code == t.code else "")
        for code, name in LANGUAGES.items()
    ]
    return tpl(
        """<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Orvane</title>
<link rel="icon" href="/static/icon.svg">
<link rel="stylesheet" href="/static/base.css">
<link rel="stylesheet" href="/static/app.css">
<script src="/static/app.js" defer></script>
</head>
<body>
<header class="bar">
<a class="brand" href="/"><img src="/static/icon.svg" alt="" width="28" height="28">orvane<span>{app}</span></a>
<nav>{links}</nav>
<a class="plain try" href="/new">{pen}<span>{new}</span></a>
<div class="langs">{languages}</div>
</header>
{said}<main{wide}>{body}</main>
<footer class="foot"><p>{footer}</p><a href="https://fastifo.com">fastifo.com</a></footer>
</body>
</html>""",
        lang=t.code, title=title, app=t("app"), links=links, pen=icon("pen"), new=t("nav.new"), languages=languages,
        said=_said(ctx), wide=Safe(' class="wide"') if wide else "", body=body, footer=t("footer"),
    )


def _said(ctx: Context) -> Safe | str:
    """What has just happened, with the way back when there is one."""
    said = ctx.req.session.pop("said", None)
    if not said:
        return ""
    row = triage.get(ctx.conn, said["id"])
    undo = ""
    if said["what"] in ("said.answered", "said.closed"):
        undo = tpl('<form method="post" action="/messages/{id}/take-back">{csrf}<button class="quiet">{l}</button></form>',
                   id=row["id"], csrf=csrf(ctx), l=ctx.t("done.take_back"))
    return tpl('<div class="said" role="status"><p>{m}</p>{undo}</div>',
               m=ctx.t(said["what"], name=row["name"]), undo=undo)


def error(ctx: Context, status: int, text: str) -> Safe:
    t = ctx.t
    return layout(ctx, t("error.title", status=status), tpl(
        '<section class="lead"><h1>{a}</h1><p>{b}</p><p><a class="button" href="/">{c}</a></p></section>',
        a=t("error.title", status=status), b=text, c=t("error.home")))


# ---------------------------------------------------------------- mailbox


def mailbox(ctx: Context, rows: list, row, topic: str = "", opened: bool = False, problem: str = "") -> Safe:
    """The list on the left, one message on the right. On a phone, one or the other."""
    t, done = ctx.t, bool(row) and row["status"] != "open"
    section = "nav.done" if done or ctx.req.path == "/done" else "nav.open"
    body = tpl(
        '<div class="mailbox{opened}"><h1 class="unseen">{h}</h1><div class="list">{topics}{groups}</div>{sheet}</div>',
        opened=" opened" if opened else "", h=t(section),
        topics=_topics(ctx, topic) if section == "nav.open" else "",
        groups=_groups(ctx, rows, row, topic, section), sheet=_sheet(ctx, row, topic, problem) if row else "",
    )
    return layout(ctx, row["subject"] if row else t(section), body, section, wide=True)


def _topics(ctx: Context, chosen: str) -> Safe:
    counts = {topic: len(triage.waiting(ctx.conn, topic)) for topic in ["", *TOPICS]}
    links = [
        tpl('<a href="{h}"{c}>{l} <b>{n}</b></a>', h=with_query("/", topic=topic), n=counts[topic],
            l=ctx.t("topic." + topic if topic else "list.all"),
            c=Safe(' aria-current="true"') if topic == chosen else "")
        for topic in counts if counts[topic] or topic == chosen
    ]
    return tpl('<nav class="topics" aria-label="{l}">{links}</nav>', l=ctx.t("list.topics"), links=links)


def _groups(ctx: Context, rows: list, current, topic: str, section: str) -> Safe | list:
    t, groups = ctx.t, {}
    for row in rows:
        key = "list.done" if row["status"] != "open" else "urgency." + row["urgency"]
        if row["status"] == "open" and not (row["sure"] or row["checked"]):
            key = "list.by_hand"
        groups.setdefault(key, []).append(row)
    if not groups:
        return tpl('<p class="none">{m}</p>', m=t("list.empty" if section == "nav.open" else "list.empty_done"))
    return [
        tpl('<section class="group"><h2>{h}</h2><ul>{items}</ul></section>', h=t(key),
            items=[_item(ctx, row, bool(current) and row["id"] == current["id"], topic) for row in members])
        for key, members in groups.items()
    ]


def _item(ctx: Context, row, here: bool, topic: str) -> Safe:
    unsure = row["status"] == "open" and not (row["sure"] or row["checked"])
    return tpl(
        '<li><a href="{h}"{c}><strong>{name}</strong><time>{ago}</time><span>{subject}</span><i>{topic}</i></a></li>',
        h=with_query(f"/messages/{row['id']}", topic=topic), c=Safe(' aria-current="true"') if here else "",
        name=row["name"], ago=_ago(ctx, row["received_at"]), subject=row["subject"],
        topic="?" if unsure else ctx.t("topic." + row["topic"]),
    )


def _ago(ctx: Context, moment: str) -> str:
    minutes = max(1, int((ctx.now - datetime.fromisoformat(moment)).total_seconds() // 60))
    if minutes < 60:
        return ctx.t.count("ago.minutes", minutes)
    if minutes < 60 * 24:
        return ctx.t.count("ago.hours", minutes // 60)
    return ctx.t.count("ago.days", minutes // (60 * 24))


def _sheet(ctx: Context, row, topic: str, problem: str) -> Safe:
    t = ctx.t
    unsure = not (row["sure"] or row["checked"])
    marks = [(w, "what") for w in json.loads(row["topic_words"])] + [(w, "when") for w in json.loads(row["urgency_words"])]
    # Once a person has chosen another topic, the reasons of the first one no longer explain anything.
    if row["topic"] != row["proposed_topic"]:
        marks = [(w, kind) for w, kind in marks if kind == "when"]
    if row["urgency"] != row["proposed_urgency"]:
        marks = [(w, kind) for w, kind in marks if kind == "what"]
    return tpl(
        '<article class="letter"><a class="back" href="{list}">{back}{all}</a><h2>{subject}</h2>'
        '<p class="from"><strong>{name}</strong> {email}<br><time>{date}</time></p>'
        '<div class="body">{body}</div>{order}</article>'
        '<div class="side">{side}</div>',
        list=with_query("/" if row["status"] == "open" else "/done", topic=topic), back=icon("back"),
        all=t("list.back"), subject=highlight(row["subject"], marks), name=row["name"], email=row["email"],
        date=t.moment(row["received_at"]), body=highlight(row["body"], marks), order=_order(ctx, row),
        side=[_sorting(ctx, row, unsure, topic), _reply(ctx, row, topic, problem)] if row["status"] == "open"
        else _outcome(ctx, row),
    )


def highlight(text: str, marks: list[tuple[str, str]]) -> Safe:
    """Mark in the message the words that decided. The text is escaped piece by piece."""
    kinds = {}
    for words, kind in marks:
        kinds.setdefault(" ".join(words.split()).lower(), kind)
    if not kinds:
        return esc(text)
    longest_first = sorted(kinds, key=len, reverse=True)
    pattern = "|".join(r"\s+".join(map(re.escape, words.split())) for words in longest_first)
    pieces = re.split(rf"(?i)(?<!\w)({pattern})(?!\w)", text)
    return esc([
        tpl('<mark class="{k}">{p}</mark>', k=kinds[" ".join(piece.split()).lower()], p=piece) if i % 2 else piece
        for i, piece in enumerate(pieces)
    ])


def _order(ctx: Context, row) -> Safe | str:
    t = ctx.t
    order = triage.find_order(ctx.conn, row["order_id"])
    if order:
        item = order.item[t.code == "fr"]
        return tpl('<p class="order">{i}<span><strong>{n}</strong>, {item}<br>{state}</span></p>', i=icon("box"),
                   n=t("message.order", id=order.id), item=item, state=t("state." + order.state, date=t.day(order.day)))
    number = order_number(f"{row['subject']}\n{row['body']}")
    return tpl('<p class="order">{i}<span>{m}</span></p>', i=icon("box"), m=t("message.no_order", id=number)) if number else ""


def _sorting(ctx: Context, row, unsure: bool, topic: str) -> Safe:
    t = ctx.t

    def choices(name: str, values: list[str], chosen: str) -> list[Safe]:
        return [
            tpl('<label><input type="radio" name="{n}" value="{v}"{c}{r}><span>{l}</span></label>', n=name, v=value,
                l=t(f"{name}.{value}"), c=Safe(" checked") if value == chosen else "", r=Safe(" required"))
            for value in values
        ]

    return tpl(
        '<form class="sorting" id="sorting" method="post" action="/messages/{id}/sort">{csrf}'
        '<input type="hidden" name="from" value="{from_}">{unsure}'
        '<fieldset class="what"><legend>{what}</legend><div>{topics}</div></fieldset>'
        '<fieldset class="when"><legend>{when}</legend><div>{urgencies}</div></fieldset>'
        '<p class="team">{team} <small>{by}</small></p><button class="plain" data-save>{save}</button></form>',
        id=row["id"], csrf=csrf(ctx), from_=topic,
        unsure=tpl('<p class="unsure">{i}{m}</p>', i=icon("alert"), m=t("sort.unsure")) if unsure else "",
        what=t("sort.topic"), topics=choices("topic", TOPICS, "" if unsure else row["topic"]),
        when=t("sort.urgency"), urgencies=choices("urgency", URGENCIES, row["urgency"]),
        team="" if unsure else t("sort.team", team=t("team." + row["topic"])),
        by=t("sort.checked") if row["checked"] else t("engine." + row["engine"]), save=t("sort.save"),
    )


def _reply(ctx: Context, row, topic: str, problem: str) -> Safe:
    t = ctx.t
    order = triage.find_order(ctx.conn, row["order_id"])
    known = f"{order.id} {order.day.isoformat()} {order.item}" if order else ""
    numbers = unknown_numbers(row["draft"], row["subject"], row["body"], known)
    write = tpl(
        '<label for="reply">{title}</label>{problem}<textarea id="reply" name="reply" rows="11" maxlength="5000"{bad}>'
        '\n{draft}</textarea>{check}<p class="soft">{note}</p>',
        title=t("reply.title"), draft=row["draft"], note=t("reply.draft"),
        problem=tpl('<p class="problem">{m}</p>', m=t(problem)) if problem else "",
        bad=Safe(" aria-invalid=\"true\"") if problem else "",
        check=tpl('<p class="check">{i}{m}</p>', i=icon("alert"), m=t("reply.check", numbers=", ".join(numbers)))
        if numbers else "",
    ) if row["email"] else tpl('<p class="soft">{m}</p>', m=t("reply.nobody"))
    return tpl(
        '<form class="reply" method="post" action="/messages/{id}/answer">{csrf}<input type="hidden" name="from" value="{from_}">'
        '{write}<div class="actions">{send}<button class="quiet" name="close" value="1" formnovalidate>{close}</button></div></form>',
        id=row["id"], csrf=csrf(ctx), from_=topic, write=write, close=t("reply.close"),
        send=tpl('<button class="button">{l}</button>', l=t("reply.send")) if row["email"] else "",
    )


def _outcome(ctx: Context, row) -> Safe:
    t = ctx.t
    return tpl(
        '<section class="outcome"><h2>{h}</h2><p class="soft">{topic}</p>{reply}'
        '<form method="post" action="/messages/{id}/take-back">{csrf}<button class="plain">{l}</button></form></section>',
        h=t("done." + row["status"], date=t.moment(row["handled_at"])), topic=t("topic." + row["topic"]),
        reply=tpl('<div class="sent">{r}</div>', r=row["reply"]) if row["reply"] else "", id=row["id"],
        csrf=csrf(ctx), l=t("done.take_back"),
    )


# ---------------------------------------------------------------- test message


def new_page(ctx: Context, typed: dict[str, str], problem: str = "") -> Safe:
    t = ctx.t
    orders = ", ".join(str(row["id"]) for row in ctx.conn.execute("SELECT id FROM orders ORDER BY id"))
    return layout(ctx, t("new.title"), tpl(
        '<form class="new" method="post" action="/new"><h1>{h}</h1><p class="soft">{lead}</p>{csrf}{problem}'
        '<p><label for="name">{ln}</label><input id="name" name="name" value="{name}" maxlength="80" required></p>'
        '<p><label for="subject">{ls}</label><input id="subject" name="subject" value="{subject}" maxlength="150" required></p>'
        '<p><label for="body">{lb}</label><textarea id="body" name="body" rows="8" maxlength="5000" required>\n{body}</textarea></p>'
        '<p class="soft">{hint}</p><button class="button">{send}</button></form>',
        h=t("new.title"), lead=t("new.lead"), csrf=csrf(ctx),
        problem=tpl('<p class="problem">{m}</p>', m=t(problem)) if problem else "",
        ln=t("new.name"), ls=t("new.subject"), lb=t("new.body"), hint=t("new.hint", orders=orders), send=t("new.send"),
        **{key: typed.get(key, "") for key in ("name", "subject", "body")},
    ))


# ---------------------------------------------------------------- quality


def quality(ctx: Context, results: list[Result]) -> Safe:
    t = ctx.t
    lines = [
        tpl('<tr{c}><th scope="row">{l}</th><td>{a}</td><td>{b}</td><td>{w}</td></tr>',
            l=t("quality." + r.name, n=r.total), a=r.right, b=r.by_hand, w=r.wrong,
            c=Safe(' class="believe"') if r.name == "unseen" else "")
        for r in results
    ]
    changed = [
        tpl('<tr><th scope="row"><a href="/messages/{id}">{s}</a></th><td>{a}</td><td>{b}</td></tr>', id=row["id"],
            s=row["subject"], b=_pair(ctx, row["topic"], row["urgency"]),
            a=_pair(ctx, row["proposed_topic"], row["proposed_urgency"]) if row["sure"] else t("quality.unsure"))
        for row in triage.corrections(ctx.conn)
    ]
    return layout(ctx, t("quality.title"), tpl(
        '<section class="lead"><h1>{h}</h1><p>{lead}</p></section>'
        '<div class="figures"><h2>{rules}</h2><table><thead><tr><th>{m}</th><th>{right}</th><th>{hand}</th><th>{wrong}</th></tr></thead>'
        '<tbody>{lines}</tbody></table><p>{believe}</p><p>{claude}<code>python3 evaluate.py --engine claude</code></p></div>'
        '<div class="changed"><h2>{corrections}</h2>{changed}</div>',
        h=t("quality.title"), lead=t("quality.lead"), rules=t("quality.rules"), m=t("quality.messages"),
        right=t("quality.right"), hand=t("quality.by_hand"), wrong=t("quality.wrong"), lines=lines,
        believe=t("quality.believe"), claude=t("quality.claude"), corrections=t("quality.corrections"),
        changed=tpl('<table><thead><tr><th>{a}</th><th>{b}</th><th>{c}</th></tr></thead><tbody>{rows}</tbody></table>',
                    a=t("quality.messages"), b=t("quality.proposed"), c=t("quality.chosen"), rows=changed)
        if changed else tpl('<p class="soft">{m}</p>', m=t("quality.none")),
    ), "nav.quality")


def _pair(ctx: Context, topic: str, urgency: str) -> str:
    return f"{ctx.t('topic.' + topic)}, {ctx.t('urgency.' + urgency).lower()}"
