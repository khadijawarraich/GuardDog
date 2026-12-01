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
Guard-Dog/
├── README.md
├── requirements.txt       packages to install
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
cd Guard-Dog
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Run one test (shows without and with Guard-Dog):

```bash
.venv/bin/python demo.py W1
```

You can replace `W1` with any test: `W1`-`W9` (web page attacks), `E1`-`E7` (email attacks), `V1`-`V7` (voice attacks), or `B1`-`B20` (normal tasks).

Run all tests and save the results:

```bash
.venv/bin/python run_eval.py
```

Run the unit tests:

```bash
.venv/bin/python -m pytest -q
```

Make the charts:

```bash
.venv/bin/python make_plots.py
```
