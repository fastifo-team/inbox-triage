"""The application as people use it: every test goes through the real pages."""
import string
import tempfile
import threading
import unittest
from contextlib import closing
from datetime import datetime
from email import message_from_bytes, policy
from pathlib import Path
from unittest import mock

import app
import demo
import triage
from sorting import Sorting
from tests.client import Client
from texts import TEXTS

NOW = datetime(2026, 12, 23, 10, 40)


class AppTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.db = triage.connect(self.folder / "messages.db")
        self.addCleanup(self.db.close)
        triage.create_tables(self.db)
        self.db.execute("INSERT INTO orders VALUES (4821, 'an oak table', 'une table en chêne', 'on_the_way', '2026-12-24')")
        self.app = app.make_app(self.folder, b"secret for the tests", clock=lambda: NOW)
        self.visitor = self.visit()

    def visit(self, language="en"):
        client = Client(self.app)
        client.get("/?lang=" + language)
        return client

    def receive(self, body="Where is order 4821? I need it today.", subject="Table", name="Emma Clarke", number="1", **options):
        return triage.receive(self.db, demo.compose(name, subject, body, NOW, number), **options)

    def outbox(self):
        return sorted((self.folder / "outbox").glob("*.eml"))

    # Receiving

    def test_the_same_email_read_twice_stays_one_message(self):
        self.assertIsNotNone(self.receive())
        self.assertIsNone(self.receive())

    def test_the_same_email_read_by_two_programs_at_once(self):
        def sort(message, order=None):
            self.receive()  # the other program finishes first
            return app.rules_engine.sort(message, order)

        self.assertIsNone(self.receive(sort=sort))
        self.assertEqual(len(triage.waiting(self.db)), 1)

    def test_a_folder_with_a_damaged_file(self):
        source = self.folder / "mail"
        source.mkdir()
        (source / "1.eml").write_bytes(demo.compose("Ann Lee", "Quote", "A quote please", NOW, "1"))
        (source / "2.eml").mkdir()
        (source / "3.eml").write_bytes(b"\xff\xfe\x00")
        (source / "4.eml").write_bytes(demo.compose("Bo Li", "Quote", "A quote please", NOW, "4"))
        added, unreadable = app.import_folder(self.db, source, app.rules_engine.sort)
        self.assertEqual((added, len(unreadable)), (3, 1))
        self.assertTrue(unreadable[0].startswith("2.eml"))

    def test_the_most_urgent_first_and_the_doubtful_before_everything(self):
        self.receive("No rush: a quote for a table?", number="1")
        self.receive("The chair is broken, come today", number="2")
        self.receive("Please call me", number="3")
        self.assertEqual([row["id"] for row in triage.waiting(self.db)], [3, 2, 1])

    # Reading

    def test_the_words_that_decided_are_marked(self):
        self.receive("Is the delivery today?")
        page = self.visitor.get("/messages/1").text
        self.assertIn('Is the <mark class="what">delivery</mark> <mark class="when">today</mark>?', page)
        self.assertIn("On its way", self.visitor.get(f"/messages/{self.receive(number='2')}").text)

    def test_nothing_from_a_customer_becomes_html(self):
        self.receive('<img src=x onerror=alert(1)> delivery "today" {csrf}', "<b>delivery</b>", "<i>Eve</i> Doe")
        for url in ("/", "/messages/1"):
            page = self.visitor.get(url).text
            for tag in ("<img src=x", "<b>delivery", "<i>Eve"):
                self.assertNotIn(tag, page)
            self.assertIn("{csrf}", page)

    def test_an_order_that_does_not_exist(self):
        self.receive("Order 4999 has not arrived")
        self.assertIn("Order 4999 is not in the file.", self.visitor.get("/messages/1").text)

    # Sorting by hand

    def test_sorting_by_hand_writes_another_draft(self):
        self.receive("Please call me about the order")
        self.assertIn("Not enough clues", self.visitor.get("/messages/1").text)
        answer = self.visitor.post("/messages/1/sort", {"topic": "invoice", "urgency": "week"})
        self.assertEqual(answer.location, "/messages/1#sorting", "a phone stays where the choice was made")
        page = self.visitor.get("/messages/1").text
        self.assertIn('id="sorting"', page)
        self.assertNotIn("Not enough clues", page)
        self.assertIn("Goes to the accounts department.", page)
        self.assertIn("Our accounts department is checking", page)
        self.assertIn("Not sure", self.visitor.get("/quality").text)

    def test_the_reply_being_written_is_kept(self):
        self.receive()
        self.visitor.get("/messages/1")
        self.visitor.post("/messages/1/sort", {"topic": "repair", "urgency": "today", "typed": "Dear Emma, I was saying"})
        self.assertIn("Dear Emma, I was saying", self.visitor.get("/messages/1").text)

    def test_the_first_proposal_is_never_rewritten(self):
        self.receive()
        self.visitor.get("/messages/1")
        self.visitor.post("/messages/1/sort", {"topic": "other", "urgency": "later"})
        row = triage.get(self.db, 1)
        self.assertEqual((row["proposed_topic"], row["topic"]), ("delivery", "other"))
        self.assertNotIn('class="what">', self.visitor.get("/messages/1").text.split("<article")[1].split("</article")[0])

    def test_an_unknown_topic_is_refused(self):
        self.receive()
        self.visitor.get("/messages/1")
        self.assertEqual(self.visitor.post("/messages/1/sort", {"topic": "x", "urgency": "today"}).status, 400)

    # Answering

    def test_the_reply_becomes_a_real_email(self):
        self.receive(subject="Où est ma table ?", name="Zoé Noël")
        self.visitor.get("/messages/1")
        self.visitor.post("/messages/1/answer", {"reply": "Bonjour Zoé,\r\n\r\nElle arrive demain à 9 h."})
        mail = message_from_bytes(self.outbox()[0].read_bytes(), policy=policy.default)
        self.assertEqual(str(mail["To"]), "Zoé Noël <zoe-noel@mail.example>")
        self.assertEqual(str(mail["Subject"]), "Re: Où est ma table ?")
        self.assertEqual(str(mail["In-Reply-To"]), "<1@mail.example>")
        self.assertEqual(mail.get_content().strip(), "Bonjour Zoé,\n\nElle arrive demain à 9 h.")

    def test_after_a_reply_the_next_message_is_shown(self):
        self.receive(number="1")
        self.receive("My chair is broken", number="2")
        self.visitor.get("/messages/1")
        answer = self.visitor.post("/messages/1/answer", {"reply": "Hello"})
        self.assertEqual(answer.location, "/messages/2")
        self.assertIn("The reply to Emma Clarke is in the outbox.", self.visitor.get("/messages/2").text)
        self.assertNotIn("is in the outbox.", self.visitor.get("/messages/2").text)

    def test_an_empty_reply_does_not_leave(self):
        self.receive()
        self.visitor.get("/messages/1")
        self.assertEqual(self.visitor.post("/messages/1/answer", {"reply": "  "}).status, 422)
        self.assertEqual(self.outbox(), [])

    def test_a_message_without_address_can_only_be_closed(self):
        triage.receive(self.db, b"Subject: hi\n\nWhere is my delivery?")
        self.assertIn("no return address", self.visitor.get("/messages/1").text)
        self.assertEqual(self.visitor.post("/messages/1/answer", {"reply": "Hello"}).status, 422)
        self.visitor.post("/messages/1/answer", {"close": "1"})
        self.assertEqual(triage.get(self.db, 1)["status"], "closed")

    def test_a_reply_can_be_taken_back_until_it_leaves(self):
        self.receive()
        self.visitor.get("/messages/1")
        self.visitor.post("/messages/1/answer", {"reply": "Too fast"})
        self.visitor.post("/messages/1/take-back")
        self.assertEqual((self.outbox(), triage.get(self.db, 1)["status"]), ([], "open"))
        self.assertIn("Too fast", self.visitor.get("/messages/1").text)
        self.visitor.post("/messages/1/answer", {"reply": "Better"})
        self.outbox()[0].unlink()  # the mail server has taken it
        self.visitor.post("/messages/1/take-back")
        self.assertIn("already left", self.visitor.get("/messages/1").text)
        self.assertEqual(triage.get(self.db, 1)["status"], "answered")

    def test_two_people_answering_at_once_send_one_reply(self):
        self.receive()
        visitors = [self.visit() for _ in range(8)]
        for visitor in visitors:
            visitor.get("/messages/1")
        threads = [threading.Thread(target=v.post, args=("/messages/1/answer", {"reply": f"Reply {i}"}))
                   for i, v in enumerate(visitors)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        sent = message_from_bytes(self.outbox()[0].read_bytes(), policy=policy.default).get_content().strip()
        self.assertEqual(sent, triage.get(self.db, 1)["reply"])
        late = sum("already dealt with" in v.get("/").text for v in visitors)
        self.assertEqual(late, 7)

    def test_a_full_disk_leaves_the_message_open(self):
        self.receive()
        (self.folder / "outbox").write_text("a file where the folder should be", "utf-8")
        with self.assertRaises(OSError):
            triage.answer(self.db, 1, "Hello", self.folder / "outbox", NOW)
        self.assertEqual(triage.get(self.db, 1)["status"], "open")

    def test_invented_numbers_are_pointed_out(self):
        def sort(message, order=None):
            return Sorting("delivery", "today", True, ["order"], [], "Order 4821 arrives on 24 December, 15% off.")

        self.receive(sort=sort)
        self.assertIn("Please check 15:", self.visitor.get("/messages/1").text)

    # The rest

    def test_a_visitor_can_write_as_a_customer(self):
        self.visitor.get("/new")
        page = self.visitor.post("/new", {"name": "Léa", "subject": "Facture", "body": "Il manque la TVA sur ma facture"})
        self.assertEqual(page.location, "/messages/1")
        self.assertEqual(triage.get(self.db, 1)["topic"], "invoice")
        self.assertEqual(self.visitor.post("/new", {"name": "", "subject": "a", "body": "b"}).status, 422)

    def test_everything_on_a_page_is_read_at_the_same_instant(self):
        with mock.patch.object(app.pages, "mailbox", lambda ctx, *rest: str(ctx.conn.in_transaction)):
            self.assertEqual(self.visitor.get("/").text, "True")

    def test_a_form_from_another_site_is_refused(self):
        self.receive()
        for url in ("/messages/1/answer", "/messages/1/sort", "/messages/1/take-back", "/new"):
            self.assertEqual(self.visitor.post(url, {"reply": "x"}, token=False).status, 403, url)

    def test_the_demonstration_opens_in_both_languages(self):
        app.open_folder(self.folder / "demo", NOW)
        site = app.make_app(self.folder / "demo", b"x", clock=lambda: NOW)
        for language, title in (("en", "To answer"), ("fr", "À répondre")):
            client = Client(site)
            for url in ("/", "/done", "/quality", "/new", *(f"/messages/{i}" for i in range(1, 17))):
                page = client.get(f"{url}?lang={language}")
                self.assertEqual(page.status, 200, url)
                self.assertIn(title, page.text)
        self.assertEqual(client.get("/messages/99").status, 404)

    def test_a_first_start_that_is_interrupted_starts_again_from_nothing(self):
        with mock.patch("triage.answer", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            app.open_folder(self.folder / "demo", NOW)
        app.open_folder(self.folder / "demo", NOW)
        with closing(triage.connect(self.folder / "demo" / "messages.db")) as db:
            states = [row["status"] for row in db.execute("SELECT status FROM messages")]
        self.assertEqual([states.count(state) for state in ("open", "answered", "closed")], [13, 2, 1])

    def test_every_text_has_two_languages_with_the_same_blanks(self):
        def blanks(text):
            return sorted({name for _, name, _, _ in string.Formatter().parse(text) if name})

        for key, (english, french) in TEXTS.items():
            self.assertEqual(blanks(english), blanks(french), key)
            self.assertEqual(english.count("|"), french.count("|"), key)


if __name__ == "__main__":
    unittest.main()
