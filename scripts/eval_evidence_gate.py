#!/usr/bin/env python3
"""What the evidence gate can and cannot tell apart.

The gate refuses, without an LLM call, when the best dense similarity among
the retrieved chunks is below ``CONFIG.retrieval.min_dense_sim``. This script
measures that score for three groups of questions over the full local index:

* answerable questions (the gold set, plus the draft set if present),
* in-domain traps: questions about the ingested companies that their filings
  cannot answer,
* off-topic questions that have nothing to do with the filings.

It reports the score range of each group, how often the gate fires on each at
the configured threshold, and how well the score ranks answerable questions
above each kind of unanswerable one (AUC; 0.5 is chance). No LLM calls.

Usage:
  python scripts/eval_evidence_gate.py            # writes results/evidence_gate.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from finground import retrieve as R
from finground.config import CONFIG
from finground.eval.datasets import load_gold_set

OFF_TOPIC = [
    "How do I bake sourdough bread at home?",
    "What is the capital of Australia?",
    "Explain how photosynthesis works.",
    "Who won the 2018 football World Cup?",
    "Write a haiku about autumn leaves.",
    "What is the boiling point of water at sea level?",
    "asdf qwer zxcv",
    "Best hiking trails near Zurich?",
    "How do I change a flat bicycle tyre?",
    "What are the symptoms of the common cold?",
    "Translate 'good morning' into Japanese.",
    "Who painted the Mona Lisa?",
    "How many players are on a cricket team?",
    "Recommend a good science fiction novel.",
    "What is the plot of Hamlet?",
    "How long should I boil an egg?",
    "What causes the northern lights?",
    "How do I tie a bowline knot?",
    "When was the Great Wall of China built?",
    "What is the square root of 144?",
]


def auc(pos: list[float], neg: list[float]) -> float:
    """Probability a random answerable question outscores a random unanswerable one."""
    p, n = np.asarray(pos)[:, None], np.asarray(neg)[None, :]
    return float(((p > n).sum() + 0.5 * (p == n).sum()) / (p.size * n.size))


def summarise(scores: list[float], threshold: float) -> dict:
    return {
        "n": len(scores),
        "min": round(min(scores), 3),
        "median": round(float(np.median(scores)), 3),
        "max": round(max(scores), 3),
        "gate_fired": sum(s < threshold for s in scores),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=CONFIG.paths.results / "evidence_gate.json")
    args = ap.parse_args()

    threshold = CONFIG.retrieval.min_dense_sim
    sets = [CONFIG.paths.results / "gold_set.jsonl", CONFIG.paths.results / "gold_set_draft.jsonl"]
    items = [it for path in sets if path.exists() for it in load_gold_set(path)]

    def score(question: str) -> float:
        return R.best_dense_sim(R.retrieve(question))

    answerable = [score(it.question) for it in items if it.answerable]
    traps = [score(it.question) for it in items if not it.answerable]
    off_topic = [score(q) for q in OFF_TOPIC]

    report = {
        "threshold": threshold,
        "question_sets": [p.name for p in sets if p.exists()],
        "note": "Draft-set questions are machine-drafted and not yet human-reviewed.",
        "answerable": summarise(answerable, threshold),
        "in_domain_traps": summarise(traps, threshold),
        "off_topic": summarise(off_topic, threshold),
        "auc_answerable_vs_in_domain_traps": round(auc(answerable, traps), 3),
        "auc_answerable_vs_off_topic": round(auc(answerable, off_topic), 3),
    }
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
