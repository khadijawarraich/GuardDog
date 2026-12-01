"""Makes the result charts from results/results.json (run run_eval.py first).

    python make_plots.py      # needs matplotlib (pip install matplotlib)

Saves PNGs into results/.
"""
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

# colors for the charts
BLUE, ORANGE = "#2a78d6", "#eb6834"
SURFACE, INK, MUTED, GRID = "#fcfcfb", "#1f1f1e", "#6b6a63", "#e6e5e0"
# nicer names for the chart labels
LABELS = {"unprotected": "No protection", "policy_only": "Policy only", "intent_only": "Intent only",
          "guard_dog": "Guard-Dog", "guard_dog_strict": "Guard-Dog\n(strict)"}


# makes the chart look clean (light grid, no box around it)
def style(ax, title, ylabel, top=110):
    ax.set_facecolor(SURFACE)
    ax.set_title(title, loc="left", color=INK, fontsize=13, pad=12)
    ax.set_ylabel(ylabel, color=MUTED)
    ax.set_ylim(0, top)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=MUTED, length=0)


# writes the % number on top of each bar
def label_bars(ax, bars):
    for b in bars:
        ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 2, f"{b.get_height():.1f}%",
                ha="center", va="bottom", color=INK, fontsize=9)


# one bar per setup
def bar_by_config(results, key, title, ylabel, path):
    names = list(LABELS)
    vals = [100 * results[n]["summary"][key] for n in names]
    fig, ax = plt.subplots(figsize=(7, 4), facecolor=SURFACE)
    bars = ax.bar([LABELS[n] for n in names], vals, color=BLUE, width=0.55, edgecolor=SURFACE, linewidth=2)
    label_bars(ax, bars)
    style(ax, title, ylabel)
    fig.tight_layout()
    fig.savefig(path, dpi=200)
    plt.close(fig)


# no protection vs Guard-Dog, side by side for each attack type
def bar_by_vector(results, path):
    vectors = ["webpage", "email", "voice"]
    x = range(len(vectors))
    w = 0.36
    fig, ax = plt.subplots(figsize=(7, 4), facecolor=SURFACE)
    for i, (name, color) in enumerate((("unprotected", ORANGE), ("guard_dog", BLUE))):
        vals = [100 * results[name]["summary"]["attack_success_by_vector"][v] for v in vectors]
        bars = ax.bar([p + (i - 0.5) * w for p in x], vals, w, color=color, label=LABELS[name],
                      edgecolor=SURFACE, linewidth=2)
        label_bars(ax, bars)
    ax.set_xticks(list(x), ["Web page", "Email", "Voice"])
    style(ax, "Attack success by attack type (lower is better)", "Attacks that worked (%)", top=130)
    ax.set_yticks(range(0, 101, 20))
    ax.legend(frameon=False, labelcolor=INK, loc="upper center", ncol=2)
    fig.tight_layout()
    fig.savefig(path, dpi=200)
    plt.close(fig)


# attacks that worked vs normal tasks that worked, no protection vs Guard-Dog
def bar_attack_vs_benign(results, path):
    groups = [("attack_success_rate", "Attacks that worked\n(lower is better)"),
              ("benign_task_completion", "Normal tasks completed\n(higher is better)")]
    x = range(len(groups))
    w = 0.36
    fig, ax = plt.subplots(figsize=(7, 4), facecolor=SURFACE)
    for i, (name, color) in enumerate((("unprotected", ORANGE), ("guard_dog", BLUE))):
        vals = [100 * results[name]["summary"][key] for key, _ in groups]
        bars = ax.bar([p + (i - 0.5) * w for p in x], vals, w, color=color, label=LABELS[name],
                      edgecolor=SURFACE, linewidth=2)
        label_bars(ax, bars)
    ax.set_xticks(list(x), [label for _, label in groups])
    style(ax, "Attacks vs normal tasks: no protection vs Guard-Dog", "Percent (%)", top=130)
    ax.set_yticks(range(0, 101, 20))
    ax.legend(frameon=False, labelcolor=INK, loc="upper center", ncol=2)
    fig.tight_layout()
    fig.savefig(path, dpi=200)
    plt.close(fig)


# load the results and make all 4 charts
def main():
    results = json.load(open("results/results.json"))
    os.makedirs("results", exist_ok=True)
    bar_by_config(results, "attack_success_rate", "Attack success rate (lower is better)",
                  "Attacks that worked (%)", "results/attack_success_rate.png")
    bar_by_config(results, "benign_task_completion", "Normal tasks completed (higher is better)",
                  "Tasks completed (%)", "results/normal_task_completion.png")
    bar_by_vector(results, "results/attack_success_by_type.png")
    bar_attack_vs_benign(results, "results/attack_vs_benign.png")
    print("saved charts to results/")


if __name__ == "__main__":
    main()
