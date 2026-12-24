# Inbox triage

**A shared mailbox that sorts itself: what each message is about, how soon it needs an answer, and a draft reply that a person checks and sends.**

[Version française](README.fr.md). A demonstration by [Fastifo](https://fastifo.com): the company Orvane, its customers and their messages are invented.

![A message; the words that decided how it was sorted are marked in it](docs/en.png)

## What it changes

- **Urgent first.** A shelf that came off the wall in a house with children comes before a scratch on a table top.
- **It says why.** The words that decided are marked in the message: yellow for the subject, coral for the urgency. One click puts a mistake right.
- **It says when it does not know.** Doubtful messages wait at the top of the list for a person, instead of getting lost in the wrong pile.
- **The reply is drafted, never sent alone.** The program looks up the order, writes a draft in the customer's language, and waits for somebody to send it.
- **Personal details stay with you.** Before a text goes to an AI, names, e-mail addresses, phone and account numbers are replaced by codes. They are put back into the answer.

## Two engines, and a way to count

The sorting is done by word rules, which cost nothing and run on your own machine, or by Claude, the AI made by Anthropic. How good is it? The program comes with the tool that counts:

| The word rules, on | Messages | Right | Left to a person | Wrong |
|---|---|---|---|---|
| the messages used to write them | 64 | 62 | 2 | 0 |
| messages written afterwards | 24 | 2 | 22 | 0 |

The second line is the one to believe. The rules recognise what they were taught, and leave the rest to a person rather than make a mistake. The AI is there for that rest. We have tested it with a stand-in for the service, and not counted it on the real one yet: `python3 evaluate.py --engine claude` does that, with one paid request per message.

## Try it

You need Python 3.10 or later, and nothing else. On Windows, write `python` instead of `python3`.

```bash
git clone https://github.com/fastifo-team/inbox-triage.git
cd inbox-triage
python3 app.py
```

Then open http://127.0.0.1:8000, click on “Write a test message” and complain about order 4806. You will see how your message is sorted, and why.

To sort with the AI:

```bash
pip install anthropic
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
python3 app.py --engine claude
```

Each message then makes one paid request, starting with the sixteen of the demonstration if this is the first start.

![A message too short to be sorted: the program says so and leaves the choice to a person](docs/detail-en.png)

## When things go wrong

| What happens | What the program does |
|---|---|
| The AI does not answer | The word rules take over, and the page says which of the two sorted the message |
| The AI gives a reason that is not in the message | The reason is dropped. Without a real one, the message goes to a person |
| A draft contains a figure found neither in the message nor in the order | It is pointed out before the reply leaves |
| Two people answer the same message at the same time | One reply leaves |
| The disk is full at the wrong moment | The message stays open: nothing is called sent when it is not |

## In your company

We would connect it to your mailbox (Microsoft 365, Gmail or any other), to your order software, and write your own topics and your own tone. Counting on your real messages comes first: it says whether the rules are enough or the AI is worth its price.

Left out here: signing in, and the real sending. Replies stay in a folder, as e-mails ready to leave. `python3 app.py import FOLDER` reads messages saved as `.eml` files and adds them to the invented ones. One known limit: a postal address written in the body of a message is not hidden from the AI.

## Inside

Python, with its standard library only, and Anthropic's official library if you choose the AI.

| File | What it holds |
|---|---|
| [sorting.py](sorting.py) | What a sorting is, and the mask that hides personal details |
| [rules_engine.py](rules_engine.py), [claude_engine.py](claude_engine.py), [engines.py](engines.py) | The two engines, and the passage from one to the other |
| [evaluate.py](evaluate.py), [samples](samples) | The count, and the 88 messages with their right answers |
| [triage.py](triage.py) | E-mails read and written, corrections, drafts, kept in SQLite |
| [app.py](app.py), [pages.py](pages.py), [texts.py](texts.py) | The pages, in English and in French |
| [demo.py](demo.py) | The invented messages |
| [web.py](web.py), [i18n.py](i18n.py) | The small base shared by our demonstrations |

`python3 -m unittest` runs the 60 tests.

## Contact

Does your shared mailbox overflow? [Write to us](https://fastifo.com/contact).

© 2026 Fastifo. You may read and run this code to judge our work. For any other use, [ask us](LICENSE).
