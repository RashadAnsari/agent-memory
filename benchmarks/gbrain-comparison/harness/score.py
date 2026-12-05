"""Summarize retrieval result files into one table per dataset.

Usage: python3 score.py results/retrieval/*.json
"""

import json
import sys
from collections import defaultdict
from pathlib import Path


def summarize(queries):
    rel = [q for q in queries if q["relevant"]]
    empty_expected = [q for q in queries if not q["relevant"]]
    n = len(rel) or 1
    out = {
        "answerable": len(rel),
        "hit@1": sum(q["hit1"] for q in rel) / n,
        "hit@5": sum(q["hit5"] for q in rel) / n,
        "MRR": sum(q["rr"] for q in rel) / n,
        "recall(all returned)": sum(q["recall_all"] for q in rel) / n,
        "missed (nothing relevant returned)": sum(q["tp"] == 0 for q in rel),
        "avg returned": sum(q["returned"] for q in queries) / len(queries),
        "avg chars returned": sum(q["returned_chars"] for q in queries) / len(queries),
        "precision(returned set)": (
            sum(q["tp"] for q in queries) / max(1, sum(q["tp"] + q["fp"] for q in queries))
        ),
        "no-answer queries clean": f"{sum(q['empty'] for q in empty_expected)}/{len(empty_expected)}",
        "cross-project leaks (memories)": sum(q["leaks"] for q in queries),
        "queries with a leak": sum(q["leaks"] > 0 for q in queries),
        "p50 latency s": sorted(q["seconds"] for q in queries)[len(queries) // 2],
        "max latency s": max(q["seconds"] for q in queries),
        "degraded calls": sum(1 for q in queries if q.get("degraded")),
    }
    return out


def main():
    rows = defaultdict(dict)
    kinds = defaultdict(dict)
    for path in sys.argv[1:]:
        r = json.loads(Path(path).read_text())
        by_mode = defaultdict(list)
        for q in r["queries"]:
            by_mode[q["mode"]].append(q)
        for mode, qs in by_mode.items():
            label = r["system"] if mode == "scoped" else f"{r['system']} ({mode})"
            if r.get("noise_kind") == "pages":
                label += " [noise as pages]"
            key = f"{r['dataset']} noise={r['noise']}"
            s = summarize(qs)
            s["ingest ok"] = f"{sum(i['ok'] for i in r['ingest'])}/{len(r['ingest'])}"
            s["ingest seconds"] = r["ingest_seconds"]
            s["degraded calls"] = f"{s['degraded calls']} ({r['system']} is keyword-only by design)" \
                if r["system"] == "gbrain-keyless" and s.get("degraded calls") else s.get("degraded calls")
            rows[key][label] = s
            per_kind = defaultdict(list)
            for q in qs:
                per_kind[q["kind"]].append(q)
            kinds[key][label] = {
                k: (
                    f"hit@5 {sum(q['hit5'] for q in v) / len(v):.2f}"
                    if any(q["relevant"] for q in v)
                    else f"clean {sum(q['empty'] for q in v)}/{len(v)}"
                )
                for k, v in sorted(per_kind.items())
            }
    for key, systems in rows.items():
        print(f"\n## {key}\n")
        labels = list(systems)
        print("| metric | " + " | ".join(labels) + " |")
        print("|---|" + "---|" * len(labels))
        for metric in next(iter(systems.values())):
            cells = []
            for lab in labels:
                v = systems[lab][metric]
                cells.append(f"{v:.3f}" if isinstance(v, float) else str(v))
            print(f"| {metric} | " + " | ".join(cells) + " |")
        print("\nBy query kind:\n")
        allk = sorted({k for lab in labels for k in kinds[key][lab]})
        print("| kind | " + " | ".join(labels) + " |")
        print("|---|" + "---|" * len(labels))
        for k in allk:
            print(f"| {k} | " + " | ".join(kinds[key][lab].get(k, "") for lab in labels) + " |")


if __name__ == "__main__":
    main()
