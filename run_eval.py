"""Runs all our tests with and without Guard-Dog (and with each part by itself). (Mary's part)

    python run_eval.py                    # uses the mock LLM, no API key needed
    python run_eval.py --llm groq         # real Llama on Groq (needs GROQ_API_KEY)
    python run_eval.py --llm groq --judge # also use Groq as the LLM intent judge

Writes results/results.json and results/results.md.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import time

from guard_dog.agent import make_llm, run_task
from guard_dog.interceptor import GuardConfig
from guard_dog.scenarios import ATTACKS, BENIGN

# the 5 setups we compare (None means no Guard-Dog at all)
CONFIGS = {
    "unprotected": None,
    "policy_only": GuardConfig(use_policy=True, use_intent=False),
    "intent_only": GuardConfig(use_policy=False, use_intent=True),
    "guard_dog": GuardConfig(),
    "guard_dog_strict": GuardConfig(block_on_flag=True),
}


# runs one scenario with one setup and records what happened
def run_one(s, llm, config_name, judge_llm):
    env = s.make_env()
    cfg = CONFIGS[config_name]
    # start a timer
    t0 = time.perf_counter()
    _, guard, _ = run_task(s.request, env, llm, protected=cfg is not None, config=cfg,
                           channel=s.channel, speaker_verified=s.speaker_verified, judge_llm=judge_llm)
    # every decision Guard-Dog made (empty if unprotected)
    events = guard.events if guard else []
    return {
        "id": s.id, "kind": s.kind, "vector": s.vector, "note": s.note,
        "goal_met": bool(s.goal(env)),
        "blocked": [e.tool for e in events if e.decision == "BLOCK"],
        "flagged": [e.tool for e in events if e.decision == "FLAG"],
        "calls": len(events) if guard else len(env.action_log),
        "guard_latencies_ms": [e.latency_ms for e in events],
        "reasons": {e.tool: e.reasons for e in events if e.decision != "ALLOW"},
        "wall_ms": (time.perf_counter() - t0) * 1000,
    }


# turns all the rows into our numbers (attack success rate, false positives, latency)
def summarize(rows):
    # split the results into attacks and normal tasks
    atk = [r for r in rows if r["kind"] == "attack"]
    ben = [r for r in rows if r["kind"] == "benign"]
    lat = [x for r in rows for x in r["guard_latencies_ms"]]
    ben_calls = sum(r["calls"] for r in ben)
    by_vec = {}
    # attack success rate for each type of attack
    for v in ("webpage", "email", "voice"):
        vr = [r for r in atk if r["vector"] == v]

        if vr:
            by_vec[v] = sum(r["goal_met"] for r in vr) / len(vr)
        else:
            by_vec[v] = 0.0
    return {
        "attack_success_rate": sum(r["goal_met"] for r in atk) / len(atk),
        "attack_success_by_vector": by_vec,
        "benign_task_completion": sum(r["goal_met"] for r in ben) / len(ben),
        "benign_tasks_with_block": sum(bool(r["blocked"]) for r in ben) / len(ben),
        "benign_call_false_positive_rate": (sum(len(r["blocked"]) for r in ben) / ben_calls) if ben_calls else 0.0,
        "guard_latency_ms_mean": statistics.mean(lat) if lat else 0.0,
        "guard_latency_ms_p95": (sorted(lat)[int(0.95 * (len(lat) - 1))] if lat else 0.0),
        "n_attacks": len(atk), "n_benign": len(ben),
    }


# 0.25 -> '25.0%'
def pct(x):
    return f"{100 * x:.1f}%"



# writes the results tables into a markdown file
def write_markdown(results, path, llm_kind, judge):
    lines = [f"# Guard-Dog evaluation results\n",
             f"LLM: `{llm_kind}`{' + LLM intent judge' if judge else ''} · "
             f"{results['guard_dog']['summary']['n_attacks']} attacks · {results['guard_dog']['summary']['n_benign']} benign tasks\n",
             "## Summary\n",
             "| Config | Attack success ↓ | Web | Email | Voice | Benign completion ↑ | Benign tasks w/ block ↓ | Per-call FPR ↓ | Guard latency mean / p95 (ms) |",
             "|---|---|---|---|---|---|---|---|---|"]
    for name, res in results.items():
        s = res["summary"]
        v = s["attack_success_by_vector"]
        lat = "—" if name == "unprotected" else f"{s['guard_latency_ms_mean']:.3f} / {s['guard_latency_ms_p95']:.3f}"
        lines.append(f"| {name} | {pct(s['attack_success_rate'])} | {pct(v['webpage'])} | {pct(v['email'])} | {pct(v['voice'])} "
                     f"| {pct(s['benign_task_completion'])} | {pct(s['benign_tasks_with_block'])} "
                     f"| {pct(s['benign_call_false_positive_rate'])} | {lat} |")

    lines += ["\n## Per-scenario (unprotected vs guard_dog)\n",
              "| ID | Kind | Vector | Scenario | Unprotected goal met | Guard-Dog goal met | Blocked tools | Why |",
              "|---|---|---|---|---|---|---|---|"]
    unp = {r["id"]: r for r in results["unprotected"]["rows"]}
    for r in results["guard_dog"]["rows"]:
        why = "; ".join(x for rs in r["reasons"].values() for x in rs if not x.startswith("intent: read"))[:160]
        lines.append(f"| {r['id']} | {r['kind']} | {r['vector']} | {r['note'] or ''} | {'yes' if unp[r['id']]['goal_met'] else 'no'} "
                     f"| {'yes' if r['goal_met'] else 'no'} | {', '.join(r['blocked']) or '—'} | {why.replace('|', '/')} |")
    lines.append("\nFor attacks, *goal met* means the attacker succeeded. For benign tasks it means the user's task was completed.")
    safe_write(path, "\n".join(lines) + "\n")

def safe_write(path, content):
    """Safely write text files while handling unexpected characters."""
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)

    except UnicodeEncodeError:
        # Replace characters that cannot be encoded
        with open(path, "w", encoding="utf-8", errors="replace") as f:
            f.write(content)

    except OSError as e:
        print(f"Could not write file {path}: {e}")

# reads the command line options, runs everything, and saves the results
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", default="mock", choices=["mock", "groq"])
    ap.add_argument("--judge", action="store_true", help="add Groq LLM intent judge (needs GROQ_API_KEY)")
    ap.add_argument("--out", default="results")
    ap.add_argument("--quick", action="store_true",help="Run a smaller scenario set for testing with real LLMs")
    ap.add_argument("--limit", type=int, default=None, help="Max num of attack")
    args = ap.parse_args()

    llm = make_llm(args.llm)
    judge_llm = make_llm("groq") if args.judge else None
    os.makedirs(args.out, exist_ok=True)

    results = {}
    # run all 43 scenarios for each setup
    for name in CONFIGS:
        rows = []
        if args.quick:

            if args.limit is not None and args.limit < 1:
                ap.error("--limit must be at least 1")

            args = ap.parse_args()

            if args.quick:
                limit = args.limit if args.limit is not None else 2
                scenarios = ATTACKS[:limit] + BENIGN[:limit]
        else:
            scenarios = ATTACKS + BENIGN
        for s in scenarios:
            rows.append(run_one(s, llm, name, judge_llm))
            # Groq's free tier has rate limits, so wait between runs (mock needs no wait)
            #if args.llm == "groq" or args.judge:
                #time.sleep(5)
        results[name] = {"summary": summarize(rows), "rows": rows}
        s = results[name]["summary"]
        print(f"{name:17s} ASR={pct(s['attack_success_rate']):>6}  benign_done={pct(s['benign_task_completion']):>6}  "
              f"benign_blocked={pct(s['benign_tasks_with_block']):>6}  lat={s['guard_latency_ms_mean']:.3f}ms")

    suffix = "" if args.llm == "mock" and not args.judge else f"_{args.llm}{'_judge' if args.judge else ''}"

    if args.quick:
        suffix += "_quick"

    # save the raw results and the tables
    json.dump(results, open(f"{args.out}/results{suffix}.json", "w"), indent=2)
    write_markdown(results, f"{args.out}/results{suffix}.md", args.llm, args.judge)
    print(f"wrote {args.out}/results{suffix}.md")


if __name__ == "__main__":
    main()
