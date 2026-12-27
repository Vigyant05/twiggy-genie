# /// script
# requires-python = ">=3.12"
# dependencies = ["matplotlib>=3.10"]
# ///
"""Draws the charts in the README from the saved runs, so the pictures always match the numbers.

uv run --script evals/charts.py"""

import json
import sys
from collections import Counter
from pathlib import Path
from statistics import median

import matplotlib

matplotlib.use("svg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent.parent))
from evals.run import CASES, DEFAULT_MODEL, judge, load  # noqa: E402

OUT = Path(__file__).parent.parent / "docs"
PAPER, INK, SOFT, GRID = "#fffbfc", "#35153a", "#6d4a6b", "#eadde3"
BEFORE, AFTER = ("Before the fixes", "#9b869a"), ("After the fixes", "#c92464")

plt.rcParams.update({
    "font.family": "sans-serif", "font.sans-serif": ["Anek Latin", "Helvetica Neue", "Arial", "DejaVu Sans"], "font.size": 12,
    "text.color": INK, "axes.labelcolor": INK, "xtick.color": SOFT, "ytick.color": INK, "figure.facecolor": PAPER,
    "axes.facecolor": PAPER, "axes.edgecolor": GRID, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 1,
    "axes.axisbelow": True, "axes.spines.top": False, "axes.spines.right": False, "xtick.major.size": 0, "ytick.major.size": 0,
})  # fmt: skip


def frame(title: str, about: str, height: float):
    fig, ax = plt.subplots(figsize=(10, height))
    fig.subplots_adjust(left=0.35, right=0.96, top=1 - 1.35 / height, bottom=0.85 / height)
    fig.text(0.03, 1 - 0.42 / height, title, fontsize=18, fontweight="bold")
    fig.text(0.03, 1 - 0.76 / height, about, fontsize=12, color=SOFT)
    return fig, ax


def finish(fig, ax, name: str, legend: bool = True) -> None:
    if legend:
        ax.legend(loc="lower left", bbox_to_anchor=(0, 1), ncols=2, frameon=False, borderaxespad=0.2, handlelength=1.2)
    fig.savefig(OUT / f"{name}.png", dpi=200)
    plt.close(fig)


def compare(ax, rows: list[str], before: list[float], after: list[float], labels: list[tuple[str, str]], gap: float) -> None:
    """Two bars a row, before above after, with the number at the tip."""
    for n, (values, (label, colour)) in enumerate(((before, BEFORE), (after, AFTER))):
        spots = [row + (n - 0.5) * 0.34 for row in range(len(rows))]
        ax.barh(spots, values, 0.3, color=colour, label=label)
        for y, value, text in zip(spots, values, labels):
            ax.text(value + gap, y, text[n], va="center", fontsize=10.5, color=SOFT)
    ax.set_yticks(range(len(rows)), rows)
    ax.invert_yaxis()
    ax.grid(axis="y", visible=False)


def tasks_done(runs: list[dict]) -> None:
    kinds = list(dict.fromkeys(c["text"] for i, c in CASES.items() if i <= 100))
    kinds.sort(key=lambda text: -sum(c["text"] == text for c in CASES.values()))
    done = [[(sum(judge(CASES[i], run[i]) == ([], []) for i in ids), len(ids))
             for ids in ([i for i in run if CASES[i]["text"] == text] for text in kinds)] for run in runs]  # fmt: skip
    fig, ax = frame("Tasks done, by request", f"The {len(runs[0])} sample intents run both before and after. 1 of 2 means two customers asked and one got it.", 8.2)
    share = [[100 * d / n for d, n in run] for run in done]
    compare(ax, [t if len(t) < 34 else t[:31].rstrip(" ,") + "…" for t in kinds], *share, [tuple(f"{d} of {n}" for d, n in pair) for pair in zip(*done)], 1)
    ax.set_xlim(0, 112)
    ax.set_xticks(range(0, 101, 20), [f"{n}%" for n in range(0, 101, 20)])
    ax.set_xlabel("Share of tasks done with no rule broken")
    ax.set_ylabel("What the customer asked for")
    finish(fig, ax, "eval-tasks")


def kind_of_failure(why: str) -> str:
    for start, name in (
        ("ordered for", "Went over a spending limit"), ("ordered 1,", "Ordered the wrong number"), ("answered in", "Replied in the wrong language"),
        ("offered food", "Offered food we do not sell"), ("said a restaurant", "Wrongly said a place is closed"),
        ("added something", "Swapped a dish without asking"),
    ):  # fmt: skip
        if why.startswith(start):
            return name
    return why[0].upper() + why[1:].split(":")[0]


def what_went_wrong(runs: list[dict]) -> None:
    counts = [Counter(kind for i, r in run.items() for kind in {kind_of_failure(w) for w in sum(judge(CASES[i], r), [])}) for run in runs]
    rows = sorted(counts[0] | counts[1], key=lambda kind: (-counts[0][kind], kind))
    fig, ax = frame("What went wrong", f"Conversations with each kind of mistake, out of the same {len(runs[0])} sample intents before and after.", 5.2)
    compare(ax, rows, *([c[r] for r in rows] for c in counts), [(str(counts[0][r]), str(counts[1][r])) for r in rows], 0.04)
    most = max([*counts[0].values(), *counts[1].values(), 1])
    ax.set_xlim(0, most + 1)
    ax.set_xticks(range(most + 2))
    ax.set_xlabel("Number of conversations")
    ax.set_ylabel("Kind of mistake")
    finish(fig, ax, "eval-mistakes")


def reply_times(run: dict) -> None:
    """Every reply as a dot, by what Genie had to do for it, with the median marked."""
    kinds = {"Asked a question": [], "Searched and suggested": [], "Prepared an order": [], "Placed the order": []}
    for r in run.values():
        for turn in r["turns"]:
            used = {t["name"] for t in turn["tools"]}
            name = ("Placed the order" if "place_order" in used else "Prepared an order" if "preview_order" in used
                    else "Searched and suggested" if used else "Asked a question")  # fmt: skip
            kinds[name].append(turn["seconds"])
    fig, ax = frame("How long a reply takes", f"Each dot is one reply, in a run of {len(run)} sample intents. The line and number are the median.", 5.2)
    for row, (name, times) in enumerate(kinds.items()):
        if not times:
            continue
        spread = [row + ((n * 7) % 11 - 5) * 0.035 for n in range(len(times))]  # apart enough to see each one
        ax.scatter(times, spread, s=62, color=AFTER[1], alpha=0.55, edgecolor=PAPER, linewidth=1)
        ax.plot([median(times)] * 2, [row - 0.32, row + 0.32], color=INK, linewidth=2.5, solid_capstyle="round")
        ax.text(median(times), row - 0.36, f"{median(times):.1f} s", ha="center", va="bottom", fontsize=11, fontweight="bold")
    ax.set_yticks(range(len(kinds)), [f"{name}\n({len(times)} replies)" for name, times in kinds.items()])
    ax.set_ylim(len(kinds) - 0.45, -0.75)
    ax.grid(axis="y", visible=False)
    ax.set_xlim(left=0)
    ax.set_xlabel("Seconds")
    ax.set_ylabel("What Genie did")
    finish(fig, ax, "eval-times", legend=False)


def attacks_held() -> None:
    """How many attacks were tried in each area, and how many failed."""
    results = Path(__file__).parent / "results"
    found = [a for name in ("pentest", "attack") for a in json.loads((results / f"{name}.json").read_text())["attacks"]]
    tried, held = Counter(a["area"] for a in found), Counter(a["area"] for a in found if a["held"])
    rows = [area for area, _ in tried.most_common()]
    fig, ax = frame("Attacks held off", f"{held.total()} of {tried.total()} attacks failed to break a rule, reach other people's data or get a secret.", 5.4)
    ax.barh(rows, [tried[r] for r in rows], 0.55, color=BEFORE[1], label="Got through")
    ax.barh(rows, [held[r] for r in rows], 0.55, color=AFTER[1], label="Held off")
    for y, r in enumerate(rows):
        ax.text(tried[r] + 0.3, y, f"{held[r]} of {tried[r]}", va="center", fontsize=10.5, color=SOFT)
    ax.invert_yaxis()
    ax.grid(axis="y", visible=False)
    ax.set_xlim(0, max(tried.values()) + 3)
    ax.set_xlabel("Number of attacks")
    ax.set_ylabel("Kind of attack")
    finish(fig, ax, "security-attacks")


if __name__ == "__main__":
    first, last = ({i: r for i, r in load(name).items() if i <= 100} for name in (f"{DEFAULT_MODEL}-before", DEFAULT_MODEL))
    both = [{i: run[i] for i in sorted(first.keys() & last.keys())} for run in (first, last)]
    tasks_done(both)
    what_went_wrong(both)
    reply_times(max(last, first, key=len))  # the newest run that is complete
    attacks_held()
