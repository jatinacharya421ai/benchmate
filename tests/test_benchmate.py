import json

import httpx
import pytest

from benchmate.agents import AGENTS, Assistant, find_faults, rule_route
from benchmate.tools import FAULTS, Tools


@pytest.fixture
def bot():
    return Assistant(Tools(), key="")


def last(events):
    return list(events)[-1]


def test_heartbeat_loss_is_explained_with_evidence(bot):
    a = last(bot.ask("What happens if the heartbeat is lost at 80%?"))
    assert "WARNING" in a["text"] and "health at 75" in a["text"] and "0x31" in a["text"]
    assert "[run 1 @ 5.55s]" in a["citations"]


def test_estop_answer_says_it_stays_latched(bot):
    assert "latched" in last(bot.ask("Simulate an emergency stop at full throttle"))["text"]


def test_short_glitch_is_not_reported_as_a_fault_state(bot):
    text = last(bot.ask("What if there is a brief I²C glitch?"))["text"]
    assert "stayed NORMAL" in text and "for a moment" in text


def test_analyst_reads_the_stored_run_without_making_a_new_one(bot):
    bot.tools.run_test(60, ["bus_stuck"])
    bot.tools.run_test(60, ["heartbeat_lost"])
    a = last(bot.ask("Why did run 1 stop?"))
    assert "FAIL-SAFE" in a["text"] and "0x43" in a["text"]
    assert bot.tools.db.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 2


def test_no_runs_and_off_topic_are_admitted(bot):
    assert "no runs yet" in last(bot.ask("Why did the last run stop?"))["text"]
    assert "don't cover that" in last(bot.ask("Who won the cricket world cup?"))["text"]
    assert "don't cover that" in last(bot.ask("<img src=x onerror=alert(1)>"))["text"]


def test_last_run_means_the_visitors_own_run(bot):
    mine = bot.tools.run_test(60, ["emergency_stop"])["run_id"]
    bot.tools.run_test(60, ["heartbeat_lost"])  # someone else's
    assert "FAIL-SAFE" in last(bot.ask("Why did the last run stop?", last_run=mine))["text"]
    assert "no runs yet" in last(bot.ask("Why did the last run stop?"))["text"]


def test_every_fault_runs_and_unknown_ones_are_refused():
    t = Tools()
    assert all("error" not in t.run_test(50, [f], 1) for f in FAULTS)
    assert "error" in t.run_test(50, ["coffee"])


def test_agents_cannot_use_tools_they_were_not_given(bot):
    assert "may not use" in bot.call("guide", "run_test", {"throttle": 100, "faults": []})["error"]


def fake(replies, seen=None):
    replies = iter(replies)

    def handler(request):
        if seen is not None:
            seen.append(json.loads(request.content))
        reply = next(replies)
        return httpx.Response(reply) if isinstance(reply, int) else httpx.Response(200, json={"candidates": [{"content": {"role": "model", "parts": reply}}]})
    return httpx.MockTransport(handler)


def test_model_loop_calls_tools_and_drops_invented_citations():
    seen = []
    bot = Assistant(Tools(), key="k", transport=fake([
        [{"functionCall": {"name": "run_test", "args": {"throttle": 80, "faults": ["heartbeat_lost"]}}}],
        [{"text": "In simulation it warned [run 1 @ 5.55s] and then exploded [run 9 @ 1.00s]."}]], seen))
    events = list(bot.ask("What if the heartbeat is lost?"))
    assert [e["type"] for e in events] == ["route", "tool", "answer"]
    assert events[-1]["citations"] == ["[run 1 @ 5.55s]"] and events[-1]["dropped"] == 1
    assert "functionResponse" in seen[1]["contents"][-1]["parts"][0]
    offered = {d["name"] for d in seen[0]["tools"][0]["functionDeclarations"]}
    assert offered == set(AGENTS["tester"]["tools"])


def test_model_failure_falls_back_to_rules():
    events = list(Assistant(Tools(), key="k", transport=fake([503])).ask("What if the heartbeat is lost?"))
    assert events[-1]["by"] == "rules" and "WARNING" in events[-1]["text"]
    assert any(e["type"] == "note" for e in events)


def test_model_only_routes_when_the_rules_are_unsure():
    bot = Assistant(Tools(), key="k", transport=fake([[{"text": '"analyst"'}]]))
    assert bot.route("hmm, the motor went quiet") == ("analyst", "Gemini")
    assert bot.route("What does 0x31 mean?") == ("guide", "rules")


def test_faults_are_found_in_plain_language():
    assert find_faults("unplug the IMU and lose the network") == ["imu_disconnect", "heartbeat_lost"]
    assert rule_route("what is an emergency stop?")[0] == "guide"
