"""The models and effort levels, the user's choice, and requests such as "change the model"."""
import json
import re
from pathlib import Path

FILE = Path(__file__).parents[1] / "settings.json"
MODELS = {      # the selector shows these: name, short description
    "claude-haiku-5-5": ("Haiku 5.5", "The fastest. For simple tasks"),
    "claude-sonnet-5-6": ("Sonnet 5.6", "A good balance of speed and skill"),
    "claude-opus-5-6": ("Opus 5.6", "Better at difficult tasks, but slower"),
    "claude-fable-5-2": ("Fable 5.2", "The most capable. It can use paid credits on some plans"),
    "gpt-6-luna": ("Luna 6", "Fast and low cost. For simple tasks"),
    "gpt-6.1-terra": ("Terra 6.1", "Fast, and good at pictures and computer use"),
    "gpt-6.2-sol": ("Sol 6.2", "For everyday work"),
    "gpt-6.3-astra": ("Astra 6.3", "The most capable. Not on all plans"),
}
EFFORTS = {"low": "Low", "medium": "Medium", "high": "High", "xhigh": "Extra high", "max": "Max"}
DEFAULT = ("claude-sonnet-5-6", "low")
FIRST = {"Claude": "claude-sonnet-5-6", "Codex": "gpt-6.1-terra"}    # of each engine

_POLITE = r"^\W*(?:(?:hey|ok|okay|please|claude|codex|sky\s?god|can you|could you|i want to|let'?s)[\s,]+)*"
_CHANGE = r"(?:change|switch|set|swap|move|go|use|select|choose|pick|put|make)"
_NUMBER = r"\d(?:[.\s-]\d)?"
_MODEL = (r"(?:(?:claude\s+|gpt[\s-]*)?(?:(?P<before>" + _NUMBER + r")[\s-]*)?"
          r"(?P<family>haiku|sonnet|opus|fable|luna|terra|sol|astra)"
          r"(?:\s*(?P<version>" + _NUMBER + r"))?|(?P<engine>claude(?:\s+code)?|codex|gpt))"
          r"(?:\s+model)?")
_EFFORT = r"(?P<effort>low|medium|high|extra[\s-]?high|x-?high|max(?:imum)?)"
_END = r"(?:\s+(?:please|now|instead))*\W*$"
OPEN = re.compile(
    _POLITE + r"(?:" + _CHANGE + r"|open|show|see)(?:\s+(?:me|to|the|your|my|a|an|another|other|"
    r"different|new|claude|codex|gpt|ai|current))*\s+(?:model|models|effort)"
    r"(?:\s+(?:level|and|the|model|effort|selector|picker|menu|list|settings?))*" + _END, re.I)
TO_MODEL = re.compile(
    _POLITE + _CHANGE + r"(?:\s+(?:the|your|my|model|it|over|back|to|from))*\s+" + _MODEL
    + r"(?:[\s,]+(?:with|and|at|on|in|the|effort|to|set|a)\b)*(?:\s+" + _EFFORT
    + r"(?:\s+effort)?)?" + _END, re.I)
TO_EFFORT = re.compile(
    _POLITE + _CHANGE + r"(?:\s+(?:the|your|my|to|at|model|effort|level|a|an))*\s+" + _EFFORT
    + r"(?P<word>\s+effort)?(?:\s+level)?" + _END, re.I)


def request(text):
    """Read a clear request to change the model or the effort. Return (model, effort), each
    None when not given, or None when the text is another request. Claude decides on those."""
    if len(text) > 90:
        return None
    if OPEN.match(text):
        return None, None
    if found := TO_MODEL.match(text):
        if found["engine"]:
            if re.search(r"\bgo\b", text, re.I):
                return None                 # "go to Claude" can be the web page
            return last("Claude" if found["engine"][:2].lower() == "cl" else "Codex"), \
                _level(found["effort"])
        model = next(m for m in MODELS if found["family"].lower() in m)
        version = re.sub(r"\D", "-", found["version"] or found["before"] or "")
        if version and f"-{version}-" not in model.replace(".", "-") + "-":
            return None                     # an older version: not in the selector
        return model, _level(found["effort"])
    if (found := TO_EFFORT.match(text)) and re.search(r"\beffort\b", text, re.I):
        return None, _level(found["effort"])
    return None


def _level(words):
    if not words:
        return None
    words = words.lower()
    return "max" if words.startswith("max") else "xhigh" if words[0] in "ex" else words


def name(model):
    return MODELS[model][0] if model in MODELS else model


def engine(model):
    """Claude Code runs the Claude models, and Codex runs the models of OpenAI."""
    return "Codex" if model.startswith("gpt") else "Claude"


def _saved():
    try:
        saved = json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def last(engine):
    """The model that the user chose last for this engine."""
    model = _saved().get(engine)
    return model if model in MODELS else FIRST[engine]


def load():
    """The choice from the last time, as (model, effort)."""
    saved = _saved()
    model, effort = saved.get("model"), saved.get("effort")
    return (model if model in MODELS else DEFAULT[0], effort if effort in EFFORTS else DEFAULT[1])


def save(model, effort):
    try:
        saved = _saved() | {"model": model, "effort": effort, engine(model): model}
        FILE.write_text(json.dumps(saved), encoding="utf-8")
    except OSError as error:
        print(f"The choice is not saved: {error}")
