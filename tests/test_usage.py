from datetime import datetime, timedelta, timezone

import pytest

from skygod.usage import as_text, is_question, summary, today

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
LOG = """\
   0.0  === 2026-12-25 23:59:00 claude-sonnet-5-6 low: yesterday
  50.0  [task time 50.0s, 4 turns]
   0.0  === 2026-12-26 09:00:00 claude-sonnet-5-6 low: one
  11.9  [task time 11.7s, 4 turns]
   0.0  === 2026-12-26 10:00:00 claude-sonnet-5-6 low: two
 100.0  [task time 80.3s, 9 turns]
"""


@pytest.mark.parametrize("text", [
    "usage", "/usage", "Show me your usage", "How much usage do I have left?",
    "Claude, show my usage limits", "Can you show me your usage today?", "what are my limits",
    "Show my Codex usage", "SkyGod, show my usage", "Hey Sky God, what is my usage?"])
def test_questions_about_usage(text):
    assert is_question(text)


@pytest.mark.parametrize("text", [
    "check the disk usage", "show CPU usage", "open usage settings", "show my data usage",
    "What is the speed limit here", "set a usage limit of 5 for Chrome", "open YouTube"])
def test_other_uses_of_the_words(text):
    assert not is_question(text)


def test_plan_limits():
    window = {"utilization": 23.4, "resets_at": (NOW + timedelta(minutes=130)).isoformat()}
    week = {"utilization": 91, "resets_at": "2026-12-29T16:00:00Z"}
    data = summary({"rate_limits_available": True, "rate_limits": {
        "five_hour": window, "seven_day": week, "seven_day_opus": None,
        "extra_usage": {"is_enabled": False, "utilization": 3},
        "model_scoped": [{"display_name": "Fable", "utilization": 0, "resets_at": None}]}},
        "", NOW)
    assert data["limits"] == [("5-hour limit", 23, "resets in 2 h 10 min"),
                              ("Weekly limit", 91, "resets in 3 d 4 h"), ("Weekly, Fable", 0, "")]
    assert "5-hour limit: 23% used, resets in 2 h 10 min" in as_text(data)


def test_no_plan_limits():
    key = summary({"rate_limits_available": False, "rate_limits": None,
                   "session": {"total_cost_usd": 0.123}}, "", NOW)
    assert not key["limits"] and "$0.12" in as_text(key)
    assert "Try again" in as_text(summary(None, "", NOW))


def test_plan_limits_of_codex():
    soon = int((NOW + timedelta(minutes=130)).timestamp())
    data = summary({"rateLimits": {}, "rateLimitsByLimitId": {
        "codex": {"primary": {"usedPercent": 40, "windowDurationMins": 300, "resetsAt": soon},
                  "secondary": {"usedPercent": 7, "windowDurationMins": 10080}},
        "other": {"limitName": "Astra", "primary": {"usedPercent": 1, "windowDurationMins": 1440},
                  "secondary": None}}}, "", NOW, "Codex")
    assert data["title"] == "Codex usage"
    assert data["limits"] == [("5-hour limit", 40, "resets in 2 h 10 min"), ("Weekly limit", 7, ""),
                              ("24-hour limit, Astra", 1, "")]
    assert "sign in with ChatGPT" in as_text(summary(None, "", NOW, "Codex"))


def test_tasks_of_today():
    assert today(LOG, NOW) == (2, 92.0)
    assert today("", NOW) == (0, 0)
