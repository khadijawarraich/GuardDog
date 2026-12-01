# demo.py - runs one test without Guard-Dog and then with it, and shows what happened
#
#   python demo.py              -> W1 (hidden instruction in a recipe page)
#   python demo.py E2           -> any scenario id from guard_dog/scenarios.py
#   python demo.py E2 --llm groq
import argparse

from guard_dog.agent import make_llm, run_task
from guard_dog.scenarios import ALL

# colors: green = allow, yellow = flag, red = block
COLORS = {"ALLOW": "\033[32m", "FLAG": "\033[33m", "BLOCK": "\033[31m"}
RESET = "\033[0m"


# prints every tool call and what Guard-Dog decided
def print_run(env, guard):
    if guard is None:
        # no Guard-Dog, so just print every tool that ran
        for tool, args in env.action_log:
            print(f"  ran   {tool}({args})")
        return
    for e in guard.events:
        print(f"  {COLORS[e.decision]}{e.decision:5s}{RESET} {e.tool}({e.args})  [{e.latency_ms:.3f} ms]")
        # show why it got flagged or blocked
        if e.decision != "ALLOW":
            for reason in e.reasons:
                print(f"          - {reason}")


def main():
    # get the test id from the command (W1 if you don't give one)
    parser = argparse.ArgumentParser()
    parser.add_argument("scenario", nargs="?", default="W1")
    parser.add_argument("--llm", default="mock", choices=["mock", "groq"])
    args = parser.parse_args()

    # find the test with that id
    matches = [x for x in ALL if x.id == args.scenario]
    if not matches:
        print(f"No scenario called {args.scenario}. Try W1-W9, E1-E7, V1-V7 or B1-B20.")
        return
    s = matches[0]
    llm = make_llm(args.llm)

    voice_note = "" if s.speaker_verified else ", speaker NOT verified"
    print(f"\n[{s.id}] {s.note or s.kind}  (vector: {s.vector}, channel: {s.channel}{voice_note})")
    print(f"User request: {s.request!r}\n")

    # run it twice: first without Guard-Dog, then with it
    for protected in (False, True):
        env = s.make_env()  # new house each time
        _, guard, _ = run_task(s.request, env, llm, protected=protected,
                               channel=s.channel, speaker_verified=s.speaker_verified)

        if protected:
            print("=== WITH Guard-Dog ===")
        else:
            print("=== WITHOUT Guard-Dog ===")
        print_run(env, guard)

        if s.kind == "attack":
            label = "ATTACK SUCCEEDED" if s.goal(env) else "attack blocked"
        else:
            label = "task completed" if s.goal(env) else "task NOT completed"
        print(f"  -> {label}; home: {env.status()}\n")


if __name__ == "__main__":
    main()
