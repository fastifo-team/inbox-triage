"""Reading e-mails, hiding personal data, sorting with words."""
import json
import unittest
from datetime import date, datetime

import demo
import evaluate
import rules_engine
from sorting import Mask, Message, Order, language_of, order_number, read_email, really_there, unknown_numbers

NOW = datetime(2026, 12, 23, 10, 40)
TABLE = Order(4821, ("an oak table", "une table en chêne"), "on_the_way", date(2026, 12, 24))


def message(body, subject="Hello", name="Emma Clarke"):
    return Message("1", name, "emma@mail.example", subject, body, NOW)


class ReadingEmails(unittest.TestCase):
    def test_accents_survive_the_journey(self):
        found = read_email(demo.compose("Élodie Noël", "Remise oubliée : 10 %", "Ça n'apparaît pas.\n", NOW, "7"))
        self.assertEqual((found.name, found.subject, found.body), ("Élodie Noël", "Remise oubliée : 10 %", "Ça n'apparaît pas."))
        self.assertEqual((found.email, found.id), ("elodie-noel@mail.example", "<7@mail.example>"))

    def test_html_only(self):
        raw = (b"From: a@mail.example\nContent-Type: text/html; charset=utf-8\n\n"
               b"<style>p{}</style><p>Fish &amp; chips<br>twice</p><script>steal()</script>")
        self.assertEqual(read_email(raw).body, "Fish & chips\ntwice")

    def test_older_messages_quoted_below_are_left_out(self):
        raw = b"From: a@mail.example\n\nStill broken.\n\nOn Mon, 21 Dec 2026, Orvane wrote:\n> Is the invoice paid?\n"
        self.assertEqual(read_email(raw).body, "Still broken.")

    def test_a_damaged_email_is_still_read(self):
        found = read_email(b"Subject: x\nDate: never\nContent-Type: text/plain; charset=martian\n\nhelp \xe9")
        self.assertEqual((found.name, found.email, found.body[:4]), ("?", "", "help"))
        self.assertNotEqual(read_email(b"one").id, read_email(b"two").id)

    def test_a_subject_cannot_add_headers_to_our_reply(self):
        raw = b"From: a@mail.example\nSubject: =?utf-8?b?SGkNCkJjYzogYkBtYWlsLmV4YW1wbGU=?=\n\nhi"
        self.assertEqual(read_email(raw).subject, "Hi Bcc: b@mail.example")

    def test_language_and_order_number(self):
        self.assertEqual(language_of("Bonjour, je n'ai pas reçu la table"), "fr")
        self.assertEqual(language_of("Hello, I have not received the table"), "en")
        self.assertEqual(order_number("Commande n° 4790, livrée hier"), 4790)
        self.assertEqual(order_number("order #4821"), 4821)
        self.assertIsNone(order_number("I ordered 12 chairs in 2024"))


class HidingPersonalData(unittest.TestCase):
    TEXT = ("I am Emma Clarke, write to emma.c+home@mail.example or call +44 7700 900123 or 06 39 98 12 34.\n"
            "Refund to GB33 BUKB 2020 1555 5555 55. Order 4821 of 28 November, 1,840 euros. Emma")

    def test_nothing_personal_is_left(self):
        hidden = Mask("Emma Clarke").hide(self.TEXT)
        for secret in ("Emma", "Clarke", "@", "7700", "39 98", "BUKB", "5555"):
            self.assertNotIn(secret, hidden)

    def test_phone_numbers_as_people_write_them(self):
        for phone in ("06 39 98 12 34", "0639981234", "06.39.98.12.34", "06-39-98-12-34", "+33 6 39 98 12 34",
                      "+33639981234", "+44 (0)7700 900123", "0033 6 39 98 12 34", "+212 639-981234"):
            self.assertEqual(Mask().hide(f"Call {phone}, please"), "Call [PHONE_1], please")

    def test_dates_and_prices_are_not_phone_numbers(self):
        for text in ("on 01.12.2026 at 14 h", "on 01/12/2026", "invoice F-2026-1187", "160 x 80 cm", "1 840 000 euros"):
            self.assertEqual(Mask().hide(text), text)

    def test_what_the_sorting_needs_is_kept(self):
        hidden = Mask("Emma Clarke").hide(self.TEXT)
        for useful in ("Order 4821", "28 November", "1,840 euros"):
            self.assertIn(useful, hidden)

    def test_everything_comes_back(self):
        mask = Mask("Emma Clarke")
        self.assertEqual(mask.restore(mask.hide(self.TEXT)), self.TEXT)

    def test_the_same_person_keeps_the_same_code(self):
        self.assertEqual(Mask("Jo Li").hide("Jo Li, or Jo, just Jo"), "[NAME_1], or [NAME_2], just [NAME_2]")


class CheckingWhatAnEngineWrites(unittest.TestCase):
    def test_an_invented_reason_is_dropped(self):
        self.assertEqual(really_there(["no  NEWS", "very angry", " "], "Still no\nnews of it"), ["no  NEWS"])

    def test_an_invented_number_is_reported(self):
        self.assertEqual(unknown_numbers("Order 4821, on 4 Dec, 15% off", "order 4821", "2026-12-04"), ["15"])


class WordRules(unittest.TestCase):
    def test_the_reason_is_given(self):
        found = rules_engine.sort(message("The table leg is broken, my son fell this morning."))
        self.assertEqual((found.topic, found.urgency, found.sure), ("repair", "today", True))
        self.assertEqual(found.topic_words[0], "broken")
        self.assertEqual(found.urgency_words, ["this morning"])

    def test_two_topics_as_strong_as_each_other_are_left_to_a_person(self):
        self.assertFalse(rules_engine.sort(message("My invoice, and my delivery.")).sure)
        self.assertFalse(rules_engine.sort(message("Could you call me back?")).sure)

    def test_repeating_a_word_does_not_make_it_stronger(self):
        self.assertFalse(rules_engine.sort(message("price price price price price")).sure)

    def test_no_rush_wins_over_a_date(self):
        self.assertEqual(rules_engine.sort(message("No rush, tomorrow or next month.")).urgency, "later")

    def test_the_draft_speaks_the_language_of_the_customer(self):
        text = rules_engine.sort(message("Bonjour, où en est ma livraison ? Commande 4821.", name="Paul Roy"), TABLE).reply
        self.assertTrue(text.startswith("Bonjour Paul,"))
        self.assertIn("Votre commande 4821, une table en chêne, a quitté l'atelier. La livraison est prévue le 24 déc. 2026.", text)

    def test_without_an_order_the_draft_asks_for_it(self):
        self.assertIn("order number", rules_engine.sort(message("Where is my delivery?")).reply)

    def test_drafts_never_contain_a_number_of_their_own(self):
        for topic in rules_engine.WORDS:
            for body in ("Bonjour, je vous écris pour la commande", "Hello, I write to you about the order"):
                for order in (TABLE, None):
                    text = rules_engine.draft(message(body), topic, order)
                    self.assertEqual(unknown_numbers(text, "4821 2026-12-24"), [], text)


class Quality(unittest.TestCase):
    def test_the_rules_are_never_wrong_without_saying_so(self):
        for name in evaluate.SETS:
            self.assertEqual(evaluate.measure(name, rules_engine.sort).wrong, 0, name)

    def test_nothing_that_worked_is_broken(self):
        known = evaluate.measure("known", rules_engine.sort)
        self.assertGreaterEqual(known.right, 62)
        self.assertGreaterEqual(known.urgency, 64)

    def test_no_message_is_in_both_sets(self):
        known, unseen = (json.loads((evaluate.SAMPLES / f"{name}.json").read_text(encoding="utf-8")) for name in evaluate.SETS)
        self.assertFalse({m["body"] for m in known} & {m["body"] for m in unseen})


if __name__ == "__main__":
    unittest.main()
