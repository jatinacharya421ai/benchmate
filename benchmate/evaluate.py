"""Score rule-based routing, fault parsing and note lookup.

    python -m benchmate.evaluate            # held-out questions, not used for tuning
    python -m benchmate.evaluate tuning     # the set the rules were improved on
"""
import json
import sys
from pathlib import Path

from benchmate.agents import find_faults, rule_route
from benchmate.tools import Docs

FOLDER = Path(__file__).resolve().parent.parent / "tests"


def main(name="heldout"):
    cases = json.loads((FOLDER / f"questions_{name}.json").read_text())
    docs, misses = Docs(), []
    score = {"route": [0, 0], "faults": [0, 0], "source": [0, 0]}
    for c in cases:
        got = {"route": rule_route(c["q"])[0], "faults": sorted(find_faults(c["q"])), "source": docs.search(c["q"], 1)[:1]}
        for key in score:
            if key in c:
                want = sorted(c[key]) if key == "faults" else [c[key]] if key == "source" and c[key] else [] if key == "source" else c[key]
                score[key][1] += 1
                score[key][0] += got[key] == want
                if got[key] != want:
                    misses.append(f"{key}: {c['q']!r} wanted {want}, got {got[key]}")
    for key, (right, total) in score.items():
        print(f"{key:7} {right}/{total}")
    print("\n".join(misses))
    return score


if __name__ == "__main__":
    main(*sys.argv[1:2])
