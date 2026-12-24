"""The AI engine, with a stand-in for the service: what is sent, and what is done with each kind of answer."""
import inspect
import json
import os
import sys
import unittest
from datetime import date, datetime
from importlib.util import find_spec
from types import SimpleNamespace
from unittest import mock

import claude_engine
import engines
from sorting import Message, Order

MESSAGE = Message("1", "Emma Clarke", "emma@mail.example", "Where is my table?",
                  "Order 4821 is late. Call me today on +44 7700 900123.\nEmma Clarke", datetime(2026, 12, 23))
ORDER = Order(4821, ("an oak table", "une table en chêne"), "on_the_way", date(2026, 12, 24))
GOOD = {"topic": "delivery", "urgency": "today", "sure": True, "topic_words": ["Order 4821 is late"],
        "urgency_words": ["today"], "reply": "Hello [NAME_1],\n\nIt arrives on 24 Dec 2026.\n\nThe Orvane team"}


class Busy(Exception):
    pass


class WrongKey(Exception):
    pass


class StandIn:
    """Answers like the service, and remembers what it was asked."""

    def __init__(self, answer=None, stop="end_turn", error=None, text=None):
        self.answer, self.stop, self.error, self.text, self.asked = answer, stop, error, text, []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **asked):
        self.asked.append(asked)
        if self.error:
            raise self.error
        text = self.text if self.text is not None else json.dumps(self.answer)
        content = [SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)]
        return SimpleNamespace(stop_reason=self.stop, content=content if text else [])


def run(client):
    return claude_engine.make_sort(client, (Busy,))(MESSAGE, ORDER)


class WhatIsSent(unittest.TestCase):
    def test_no_personal_data_leaves(self):
        client = StandIn(GOOD)
        run(client)
        sent = json.dumps(client.asked, ensure_ascii=False)
        for secret in ("Emma", "Clarke", "7700", "emma@"):
            self.assertNotIn(secret, sent)
        self.assertIn("Order 4821 is late", sent)
        self.assertIn("24 Dec 2026", sent)

    def test_the_answer_must_have_a_given_form(self):
        client = StandIn(GOOD)
        run(client)
        form = client.asked[0]["output_config"]["format"]
        self.assertEqual(form["type"], "json_schema")
        self.assertEqual(sorted(form["schema"]["required"]), sorted(form["schema"]["properties"]))
        self.assertFalse(form["schema"]["additionalProperties"])

    def test_a_message_without_order_says_so(self):
        self.assertIn("No order was found", claude_engine.request("hello", None))


class WhatIsDoneWithTheAnswer(unittest.TestCase):
    def test_the_name_comes_back_in_the_draft(self):
        found = run(StandIn(GOOD))
        self.assertTrue(found.reply.startswith("Hello Emma Clarke,"))
        self.assertEqual((found.topic, found.urgency, found.sure), ("delivery", "today", True))

    def test_without_a_real_reason_the_message_goes_to_a_person(self):
        found = run(StandIn({**GOOD, "topic_words": ["the customer is furious"]}))
        self.assertEqual((found.sure, found.topic_words), (False, []))

    def test_an_engine_that_doubts_is_listened_to(self):
        self.assertFalse(run(StandIn({**GOOD, "sure": False})).sure)


class WhenTheServiceDoesNotHelp(unittest.TestCase):
    def test_the_rules_take_over(self):
        problems = {
            "busy": StandIn(error=Busy("try later")),
            "refused": StandIn(GOOD, stop="refusal"),
            "cut short": StandIn(GOOD, stop="max_tokens"),
            "wrong form": StandIn(GOOD, stop="schema_enforcement_failed"),
            "not JSON": StandIn(text="Sure! Here is"),
            "empty": StandIn(text=""),
            "unknown topic": StandIn({**GOOD, "topic": "weather"}),
            "no reply": StandIn({**GOOD, "reply": " "}),
        }
        for name, client in problems.items():
            with self.subTest(name):
                sort = claude_engine.make_sort(client, (Busy,))
                found, engine = engines.sort_or_fall_back(sort, MESSAGE, ORDER)
                self.assertEqual((engine, found.topic), ("rules", "delivery"))

    def test_a_wrong_key_is_not_hidden(self):
        with self.assertRaises(WrongKey):
            engines.sort_or_fall_back(claude_engine.make_sort(StandIn(error=WrongKey()), (Busy,)), MESSAGE, ORDER)

    def test_the_engine_that_answered_is_known(self):
        _, engine = engines.sort_or_fall_back(claude_engine.make_sort(StandIn(GOOD), (Busy,)), MESSAGE, ORDER)
        self.assertEqual(engine, "claude")


class WithoutTheLibrary(unittest.TestCase):
    def test_it_says_what_to_install(self):
        with mock.patch.dict(sys.modules, {"anthropic": None}), self.assertRaisesRegex(SystemExit, "pip install anthropic"):
            claude_engine.connect()


@unittest.skipUnless(find_spec("anthropic"), "pip install anthropic")
class OfficialLibrary(unittest.TestCase):
    """Nothing is asked from the service: only that the library knows everything we use."""

    def test_it_knows_what_we_send_and_the_errors_we_expect(self):
        import anthropic

        client = StandIn(GOOD)
        run(client)
        create = anthropic.Anthropic(api_key="not a key").beta.messages.create
        self.assertLessEqual(set(client.asked[0]), set(inspect.signature(create).parameters))
        with mock.patch.dict(os.environ, ANTHROPIC_API_KEY="not a key"):
            self.assertTrue(callable(claude_engine.connect()))


if __name__ == "__main__":
    unittest.main()
