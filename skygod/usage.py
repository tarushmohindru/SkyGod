"""The usage panel: the limits of the Claude plan, and the tasks of this app today."""
import re
from datetime import datetime, timezone

# Only complete questions about Claude's usage. For all other words, such as "disk usage",
# Claude decides.
QUESTION = re.compile(r"""^\W*
    (?:(?:hey|ok|okay|please|claude|sky\s?god|can\syou|could\syou)[\s,]+)*
    (?:show|open|check|see|display|view|tell|give|what'?s|what\sis|what\sare|how\s(?:much|many)
       |how\sis)?
    (?:\s*\b(?:me|is|are|of|your|my|the|our|its|claude'?s?|sky\s?god'?s?|current|plan|total|weekly
        |remaining|usage|limits?|quota)\b)*
    \s*\b(?:usage|limits?|quota)\b
    (?:\s+(?:left|panel|today|now|right\snow|so\sfar|please|this\sweek|is\sleft|are\sleft|remaining
        |(?:do|have)\s(?:i|we|you)(?:\s(?:have|got|used?))?))*
    \W*$""", re.I | re.X)

LIMITS = (("five_hour", "5-hour limit"), ("seven_day", "Weekly limit"),
          ("seven_day_opus", "Weekly, Opus"), ("seven_day_sonnet", "Weekly, Sonnet"),
          ("extra_usage", "Extra usage"))


def is_question(text):
    return len(text) < 90 and bool(QUESTION.match(text))


def duration(seconds):
    minutes, hours, days = int(seconds // 60), int(seconds // 3600), int(seconds // 86400)
    if days:
        return f"{days} d {hours % 24} h"
    if hours:
        return f"{hours} h {minutes % 60} min"
    return f"{minutes} min {int(seconds % 60)} s" if seconds < 600 else f"{minutes} min"


def resets(when, now):
    if not when:
        return ""
    left = (datetime.fromisoformat(when.replace("Z", "+00:00")) - now).total_seconds()
    return f"resets in {duration(left)}" if left > 0 else "resets now"


def today(log, now):
    """Count today's tasks in the text of the log file. Return (tasks, seconds)."""
    tasks = seconds = 0
    counts = False
    for line in log.splitlines():
        if start := re.search(r"=== (\d{4}-\d\d-\d\d) ", line):
            counts = start[1] == f"{now:%Y-%m-%d}"
            tasks += counts
        elif counts and (end := re.search(r"\[task time ([\d.]+)s", line)):
            seconds += float(end[1])
    return tasks, seconds


def summary(answer, log, now=None):
    """Return {"limits": [(name, percent, when it resets)], "notes": [text]}.
    `answer` is Claude Code's reply to `get_usage`, or None when it gave no reply."""
    now = now or datetime.now(timezone.utc)
    windows = (answer or {}).get("rate_limits") or {}
    rows = [(name, windows.get(key)) for key, name in LIMITS]
    rows += [(f"Weekly, {w.get('display_name')}", w) for w in windows.get("model_scoped") or []]
    limits, seen = [], set()
    for name, window in rows:
        percent = (window or {}).get("utilization")
        if percent is not None and name not in seen and window.get("is_enabled", True):
            seen.add(name)
            limits.append((name, round(percent), resets(window.get("resets_at"), now)))
    notes = []
    if not limits:
        if answer and not answer.get("rate_limits_available"):
            notes.append("Plan limits show only when you sign in with a Claude subscription.")
            cost = (answer.get("session") or {}).get("total_cost_usd") or 0
            notes.append(f"Since the app started: about ${cost:.2f} (estimate).")
        else:
            notes.append("Claude did not send the plan limits. Try again in a minute.")
    tasks, seconds = today(log, now.astimezone())
    notes.append(f"This app today: {tasks} {'task' if tasks == 1 else 'tasks'}, "
                 f"{duration(seconds)} of work")
    return {"limits": limits, "notes": notes}


def as_text(data):
    lines = [f"{name}: {percent}% used" + (f", {when}" if when else "")
             for name, percent, when in data["limits"]]
    return "\n".join(lines + data["notes"])
