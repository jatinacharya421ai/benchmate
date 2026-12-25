"""What the agents can do. Every result carries the citations an answer is allowed to use."""
import json
import math
import re
import sqlite3
import threading
from collections import Counter
from pathlib import Path

from benchmate.sentinel.sim.bench import Bench

ROOT = Path(__file__).resolve().parent.parent
STATES = ["NORMAL", "WARNING", "DEGRADED", "FAIL-SAFE"]
FAULTS = {
    "imu_noise": "noise", "imu_disconnect": "disconnect", "throttle_spoof": "spoof", "emergency_stop": "estop",
    "heartbeat_lost": "heartbeat_lost", "bus_glitch": "bus_glitch_ms", "bus_stuck": "bus_stuck", "adc_failure": "adc_fail",
}
FAULT_AT = 5.0  # arm, ramp up and settle first


# ---------- documents ----------
def _words(text):
    text = text.lower().replace("²", "2").replace("fail-safe", "failsafe").replace("e-stop", "emergency stop")
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in re.findall(r"0x\d+|[a-z0-9]+", text)]


COMMON = set("a an and are at be by can do does how i in is it of on or the to was what when which why with that this for from about any as give has have if me my tell there they use used we will write you your".split())


class Docs:
    def __init__(self, folder=ROOT / "knowledge"):
        self.sections, self.keywords = {}, {}
        for path in sorted(Path(folder).glob("*.md")):
            for block in path.read_text(encoding="utf-8").split("## ")[1:]:
                title, body = block.split("\n", 1)
                name, body = f"{path.stem}: {title.strip()}", body.strip()
                keywords = ""
                if body.startswith("Keywords: "):  # indexed, never shown
                    keywords, body = body.removeprefix("Keywords: ").split("\n", 1)
                self.sections[name] = body
                self.keywords[name] = keywords
        self.bags = {k: Counter(_words(k) * 3 + _words(self.keywords[k]) * 2 + _words(v)) for k, v in self.sections.items()}
        self.mean = sum(map(lambda b: b.total(), self.bags.values())) / len(self.bags)

    def search(self, query, k=2):
        """BM25 with titles weighted three times."""
        terms, n, scored = {w for w in _words(query) if len(w) > 1} - COMMON, len(self.bags), []
        for name, bag in self.bags.items():
            score = 0
            for t in terms & bag.keys():
                df = sum(t in b for b in self.bags.values())
                tf = bag[t]
                score += math.log(1 + (n - df + 0.5) / (df + 0.5)) * tf * 2.5 / (tf + 1.5 * (0.25 + 0.75 * bag.total() / self.mean))
            if score > 1.5:
                scored.append((score, name))
        return [name for _, name in sorted(scored, reverse=True)[:k]]


# ---------- runs ----------
SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY, throttle REAL, faults TEXT, hold_s REAL);
CREATE TABLE IF NOT EXISTS samples (run_id INTEGER REFERENCES runs(id), t REAL, state INTEGER, dtc INTEGER, request REAL,
  act REAL, rpm REAL, health REAL, armed INTEGER, PRIMARY KEY (run_id, t));
"""
EVENTS = """
WITH steps AS (
  SELECT *, LAG(state) OVER w AS old_state, LAG(dtc) OVER w AS old_dtc, LAG(armed) OVER w AS old_armed
  FROM samples WHERE run_id = ? WINDOW w AS (ORDER BY t))
SELECT t, state, dtc, act, health, armed, state != old_state, dtc != old_dtc, armed != old_armed FROM steps
WHERE t >= ? AND (state != old_state OR dtc != old_dtc OR armed != old_armed) ORDER BY t
"""


class Tools:
    def __init__(self, db=":memory:"):
        self.docs = Docs()
        self.db = sqlite3.connect(db, check_same_thread=False)
        self.db.executescript(SCHEMA)
        self.lock = threading.Lock()  # the C bench is a single instance

    def search_docs(self, query):
        """Search the SENTINEL notes."""
        return {"passages": [{"cite": f"[{n}]", "text": self.docs.sections[n]} for n in self.docs.search(str(query))]}

    def explain_code(self, code):
        """Look up a fault code such as 0x31."""
        name = next((n for n in self.docs.sections if n.startswith(f"faults: {str(code).lower()} ")), None)
        return {"cite": f"[{name}]", "text": self.docs.sections[name]} if name else {"error": f"no fault code {code}"}

    def run_test(self, throttle=80, faults=(), hold_s=4):
        """Drive the simulated bench, inject faults at 5 s, hold them, clear them, and watch 8 s of recovery."""
        faults = [f for f in dict.fromkeys(faults)]
        unknown = [f for f in faults if f not in FAULTS]
        if unknown:
            return {"error": f"unknown faults {unknown}; choose from {sorted(FAULTS)}"}
        throttle, hold_s = min(100, max(0, float(throttle))), min(20, max(0.2, float(hold_s)))
        with self.lock:
            b = Bench(1)
            rows = b.run(2.5) + b.ramp(throttle) + b.run(1.5)
            b.set(**{FAULTS[f]: 90 if f == "bus_glitch" else 1 for f in faults})
            rows += b.run(hold_s)
            b.set(**{FAULTS[f]: 0 for f in faults if f != "bus_glitch"})
            rows += b.run(8)
            run_id = self.db.execute("INSERT INTO runs (throttle, faults, hold_s) VALUES (?,?,?)",
                                     (throttle, json.dumps(faults), hold_s)).lastrowid
            self.db.executemany("INSERT INTO samples VALUES (?,?,?,?,?,?,?,?,?)", [
                (run_id, round(r["time"], 2), int(r["state"]), int(r["dtc"]), r["request"], round(r["act"], 1),
                 round(r["rpm"], 1), round(r["health"], 1), int(r["armed"])) for r in rows])
            self.db.commit()
        return self.read_run(run_id)

    def read_run(self, run_id=None):
        """Events and extremes from a stored run. Leave run_id out for the latest."""
        run = self.db.execute("SELECT id, throttle, faults, hold_s FROM runs WHERE id = COALESCE(?, (SELECT MAX(id) FROM runs))",
                              (run_id,)).fetchone()
        if not run:
            return {"error": "no such run" if run_id else "no runs yet"}
        run_id, throttle, faults, hold_s = run
        events = []
        for t, state, dtc, act, health, armed, new_state, new_dtc, new_armed in self.db.execute(EVENTS, (run_id, FAULT_AT)):
            what = ([f"state {STATES[state]}"] if new_state else []) + ([f"code 0x{dtc:02x}" if dtc else "code cleared"] if new_dtc else []) \
                + ([("armed" if armed else "disarmed")] if new_armed else [])
            events.append({"cite": f"[run {run_id} @ {t:.2f}s]", "t": t, "what": ", ".join(what), "allowed_pct": act, "health": health})
        low, worst, codes = self.db.execute(
            "SELECT MIN(act), MAX(state), GROUP_CONCAT(DISTINCT CASE WHEN dtc THEN printf('0x%02x', dtc) END) FROM samples WHERE run_id=? AND t>?",
            (run_id, FAULT_AT)).fetchone()
        end = self.db.execute("SELECT t, state, act, armed FROM samples WHERE run_id=? ORDER BY t DESC LIMIT 1", (run_id,)).fetchone()
        during = self.db.execute("SELECT act FROM samples WHERE run_id=? AND t<=? ORDER BY t DESC LIMIT 1", (run_id, FAULT_AT + hold_s)).fetchone()[0]
        return {
            "run_id": run_id, "throttle_pct": throttle, "faults": json.loads(faults), "fault_from_s": FAULT_AT, "fault_to_s": FAULT_AT + hold_s,
            "events": events, "worst_state": STATES[worst], "codes": codes.split(",") if codes else [], "lowest_allowed_pct": low,
            "allowed_pct_at_end_of_fault": during,
            "end": {"cite": f"[run {run_id} @ {end[0]:.2f}s]", "state": STATES[end[1]], "allowed_pct": end[2], "armed": bool(end[3])},
        }

    def samples(self, run_id):
        return [dict(zip(("t", "state", "request", "act", "rpm"), r)) for r in self.db.execute(
            "SELECT t, state, request, act, rpm FROM samples WHERE run_id=? ORDER BY t", (run_id,))]
