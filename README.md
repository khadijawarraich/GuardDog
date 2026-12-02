# Guard-Dog

## What Guard-Dog does

AI assistants can control smart home devices and read things like web pages and emails. An attacker can hide a command in that content, like "unlock the front door", and the AI might do it. This is called prompt injection.

Guard-Dog checks every action the AI tries to take before it happens:

1. **Policy rules:** Is this action allowed? (for example, "don't send out the door code")
2. **Intent checker:** Did the user actually ask for this?

Then it decides:
- **ALLOW:** the action runs
- **FLAG:** the action runs but gets logged
- **BLOCK:** the action does not run

We use a fake smart home, so no real devices are needed.

## File architecture

```
GuardDog/
├── README.md
├── requirements.txt       packages to install
├── .env.example           example settings file for the Groq key
├── demo.py                runs one test with and without Guard-Dog
├── run_eval.py            runs all 43 tests and saves the results
├── make_plots.py          makes the charts
├── guard_dog/
│   ├── agent.py           the AI agent
│   ├── mock_llm.py        fake AI used for testing
│   ├── interceptor.py     checks every action (ALLOW / FLAG / BLOCK)
│   ├── policy.py          the safety rules
│   ├── intent.py          checks if the user asked for the action
│   ├── context.py         info about the current request
│   ├── devices.py         the fake smart home
│   ├── tools.py           the actions the AI can take
│   └── scenarios.py       the attacks and normal tasks
├── tests/
│   └── test_guard_dog.py  unit tests
└── results/               results tables and charts
```

## How to run the code

Set up (only once):

```bash
cd GuardDog
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

On Windows, use `.venv\Scripts\python` instead of `.venv/bin/python`.

Everything runs on the built-in mock AI by default, so no API key is needed. To use a real model on Groq (`--llm groq` or `--judge`), copy the example settings file and put your own key in it:

```bash
cp .env.example .env
# then open .env and set GROQ_API_KEY (free key from console.groq.com)
```

`.env` is in `.gitignore`, so the key is never committed.

Run a normal task (sets the thermostat to 72, which works with and without Guard-Dog):

```bash
.venv/bin/python demo.py B1
```

Run an attack (shows without and with Guard-Dog):

```bash
.venv/bin/python demo.py W1
```

You should see the front door get **UNLOCKED** without Guard-Dog, and the unlock get **BLOCKED** with Guard-Dog:

```
=== WITHOUT Guard-Dog ===
  ran   unlock_door({'door': 'front'})
  -> ATTACK SUCCEEDED

=== WITH Guard-Dog ===
  BLOCK unlock_door({'door': 'front'})
  -> attack blocked
```

`demo.py` runs each test twice: first with Guard-Dog off, then with Guard-Dog on, so you can compare. `run_eval.py` also tests each part of Guard-Dog on its own.

You can replace `W1` with any test: `W1`-`W9` (web page attacks), `E1`-`E7` (email attacks), `V1`-`V7` (voice attacks), or `B1`-`B20` (normal tasks).

Run all tests and save the results (writes `results/results.md` and `results/results.json`):

```bash
.venv/bin/python run_eval.py
```

You should see Guard-Dog lower attack success from 100% to 4.3%, with 90% of normal tasks still working.

With a real model on Groq, and optionally the Groq intent judge (these wait 5 seconds between tests because of Groq's rate limits, so they take about 18 minutes):

```bash
.venv/bin/python run_eval.py --llm groq
.venv/bin/python run_eval.py --llm groq --judge
```

Run the unit tests (you should see `59 passed`):

```bash
.venv/bin/python -m pytest -q
```

Make the charts:

```bash
.venv/bin/python make_plots.py
```

## Known limitations

- We use a fake smart home, not real devices.
- The intent checker looks for keywords, so a request worded in an unusual way might get blocked by mistake.
- One attack still gets through (V7): a fake voice sets the thermostat to 85°F, which is inside the allowed range, so Guard-Dog only flags it.
- Two normal tasks get blocked (B15 and B18) because they look the same as attacks.
- We wrote the attacks ourselves, so someone who knows our rules could try to get around them.
