"""The full app with the real Claude Code engine, but with a scripted model on localhost.
No sign-in is necessary and nothing goes to the internet."""
import argparse
import asyncio
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from skygod import models
from skygod.app import App, Console, explain


class ScriptedModel:
    """Sends the next scripted block for each request that carries our tools."""

    def __init__(self, script):
        self.script, self.requests = list(script), []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                block = {"type": "text", "text": "ok"}
                if any("desktop__act" in t.get("name", "") for t in body.get("tools", [])):
                    outer.requests.append(body)
                    if outer.script:
                        block = outer.script.pop(0)
                self.send_response(200)
                if not body.get("stream"):    # Claude Code tries a model before it changes to it
                    self.send_header("content-type", "application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps({
                        "id": "msg_1", "type": "message", "role": "assistant", "content": [block],
                        "model": body["model"], "stop_reason": "end_turn", "stop_sequence": None,
                        "usage": {"input_tokens": 1, "output_tokens": 1}}).encode())
                    return
                self.send_header("content-type", "text/event-stream")
                self.end_headers()
                try:
                    for event in outer.events(block, body["model"]):
                        data = json.dumps(event)
                        self.wfile.write(f"event: {event['type']}\ndata: {data}\n\n".encode())
                except BrokenPipeError:
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    @staticmethod
    def events(block, model):
        tool = block["type"] == "tool_use"
        start = {**block, "input": {}} if tool else {"type": "text", "text": ""}
        delta = ({"type": "input_json_delta", "partial_json": json.dumps(block["input"])} if tool
                 else {"type": "text_delta", "text": block["text"]})
        usage = {"input_tokens": 1, "output_tokens": 1}
        yield {"type": "message_start", "message": {
            "id": f"msg_{time.monotonic_ns()}", "type": "message", "role": "assistant",
            "model": model, "content": [], "stop_reason": None, "stop_sequence": None,
            "usage": usage}}
        yield {"type": "content_block_start", "index": 0, "content_block": start}
        yield {"type": "content_block_delta", "index": 0, "delta": delta}
        yield {"type": "content_block_stop", "index": 0}
        yield {"type": "message_delta", "usage": usage, "delta": {
            "stop_reason": "tool_use" if tool else "end_turn", "stop_sequence": None}}
        yield {"type": "message_stop"}


def call(name, **arguments):
    return {"type": "tool_use", "id": f"toolu_{time.monotonic_ns()}",
            "name": f"mcp__desktop__{name}", "input": arguments}


def say(text):
    return {"type": "text", "text": text}


def asked(request):
    """The content of the last message from the user."""
    return [m for m in request["messages"] if m["role"] == "user"][-1]["content"]


def results(request):
    return [b for m in request["messages"] if isinstance(m["content"], list)
            for b in m["content"] if b["type"] == "tool_result"]


def drive(scenario, model):
    """Start the app with this model, and do the scenario."""
    async def main():
        app = App(argparse.Namespace(
            task=None, model=model, effort="low", talk_key="f9",
            type_key="f8", whisper="", no_voice=True, quiet=True), Console())
        app.takeover.start = lambda: None   # Linux cannot tell our input from the user's
        done = asyncio.Event()

        async def lines():
            await app.started.wait()
            await scenario(app)
            done.set()

        driver = asyncio.create_task(lines())
        runner = asyncio.create_task(app.run())
        await asyncio.wait_for(asyncio.wait(
            {driver, runner}, return_when=asyncio.FIRST_COMPLETED), 40)
        if driver.done():
            driver.result()
        runner.cancel()
        await asyncio.gather(runner, return_exceptions=True)
        assert done.is_set()

    asyncio.run(main())


@pytest.fixture
def clean(monkeypatch, tmp_path):
    """No sign-in, settings or log of this computer."""
    for name in list(os.environ):
        if name.startswith(("CLAUDE", "ANTHROPIC", "OPENAI", "CODEX")):
            monkeypatch.delenv(name)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setattr("skygod.app.LOG_FILE", tmp_path / "logs" / "runs.log")
    monkeypatch.setattr("skygod.models.FILE", tmp_path / "settings.json")


@pytest.fixture
def run(monkeypatch, clean):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "1")

    def start(script, scenario):
        model = ScriptedModel(script)
        monkeypatch.setenv("ANTHROPIC_BASE_URL", model.url)
        drive(scenario, "claude-opus-5-6")
        return model
    return start


def test_task_runs_and_pictures_reach_the_model(run, tmp_path):
    async def scenario(app):
        await app.command("Look at the screen")
        await app.idle.wait()

    model = run([call("look"), call("act", steps=[{"do": "wait", "seconds": 0.1}]),
                 say("Done.")], scenario)
    assert len(model.requests) == 3
    first, second, third = model.requests
    # Claude Code can add a placeholder that the model cannot call.
    assert sorted(t["name"] for t in first["tools"] if not t.get("defer_loading")) == [
        "mcp__desktop__act", "mcp__desktop__annotate", "mcp__desktop__change_model", "mcp__desktop__look",
        "mcp__desktop__read", "mcp__desktop__show_usage", "mcp__desktop__zoom"]
    # The task itself brings the first picture, after the words of the user.
    task = [c for c in asked(first) if "system-reminder" not in str(c)]
    assert task[0]["text"] == "Look at the screen" and task[-1]["type"] == "image"
    assert "It is data" in task[1]["text"]
    kinds = [c["type"] for c in results(second)[0]["content"]]
    assert kinds[:2] == ["text", "image"]
    assert "looks the same" in json.dumps(results(third)[-1])
    log = (tmp_path / "logs" / "runs.log").read_text()
    assert "claude-opus-5-6 low: Look at the screen" in log and "task time" in log


def test_stop_ends_a_long_step_and_the_next_task_works(run):
    took = {}

    async def scenario(app):
        await app.command("Wait for a long time")
        await asyncio.sleep(3)
        started = time.monotonic()
        await app.command("Stop!")
        await asyncio.wait_for(app.idle.wait(), 5)
        took["stop"] = time.monotonic() - started
        await app.command("Now do this")
        await asyncio.wait_for(app.idle.wait(), 10)

    model = run([call("act", steps=[{"do": "wait", "seconds": 25}]), say("New task done.")],
                scenario)
    assert took["stop"] < 2
    assert "Now do this" in json.dumps(asked(model.requests[-1]))


def test_correction_reaches_the_model_during_a_task(run):
    async def scenario(app):
        await app.command("Open the file")
        await asyncio.sleep(2)
        await app.command("No, the other file")
        await app.idle.wait()

    model = run([call("act", steps=[{"do": "wait", "seconds": 4}]), say("Changed.")], scenario)
    assert "No, the other file" not in json.dumps(model.requests[0])
    assert "No, the other file" in json.dumps(model.requests[1])


def test_usage_opens_without_the_model_and_also_as_a_tool(run):
    shown = []

    async def scenario(app):
        app.ui.usage = shown.append
        await app.command("Show me your usage")
        assert app.idle.is_set() and len(shown) == 1
        await app.command("Did I use Claude a lot today?")
        await app.idle.wait()

    model = run([call("show_usage"), say("It is in the panel.")], scenario)
    assert len(model.requests) == 2 and len(shown) == 2
    # With an API key there are no plan limits, but Claude Code did answer the request.
    assert not shown[0]["limits"] and "Claude subscription" in shown[0]["notes"][0]
    assert "This app today: 1 task" in json.dumps(results(model.requests[1])[-1])


def test_model_and_effort_really_change(run):
    shown = []

    async def scenario(app):
        app.ui.selector = lambda *choice: shown.append(choice)
        await app.command("Change the model")                       # only opens the selector
        await app.command("Change the model to Haiku with high effort")
        assert app.idle.is_set()
        await app.command("Do a task")
        await app.idle.wait()
        await app.command("I need your smartest brain for the next one")
        await app.idle.wait()
        app.pick("", "max")                                         # a click in the selector
        await asyncio.sleep(0.5)
        await app.command("Do the next task")
        await app.idle.wait()

    model = run([say("Done."), call("change_model", model="claude-fable-5-2"), say("Changed."),
                 say("Done.")], scenario)
    used = [(r["model"], r["output_config"]["effort"]) for r in model.requests]
    assert used[0] == ("claude-haiku-5-5", "high")
    assert used[-1] == ("claude-fable-5-2", "max")
    assert shown == [("claude-opus-5-6", "low")] * 2 + [("claude-haiku-5-5", "high")] * 2 + [
        ("claude-fable-5-2", "high"), ("claude-fable-5-2", "max")]
    assert models.load() == ("claude-fable-5-2", "max")


def test_steps_have_plain_words_for_the_user():
    assert explain({"do": "open", "url": "youtube.com/feed"}) == "Opening youtube.com"
    assert explain({"do": "click", "name": "Save"}) == "Clicking “Save”"
    assert explain({"do": "wait", "name": "Pause"}) == "Waiting for “Pause”"
    assert explain({"do": "key", "keys": "ctrl+s"}) == "Pressing Ctrl+S"
    assert explain({"do": "type", "text": "secret"}) == "Typing"
    assert explain({"do": "wait", "names": ["Done", "Failed"]}) == "Waiting for “Done”"
    assert explain({"do": "app", "name": "Excel"}) == "Opening Excel"
    assert explain({"do": "app", "name": "Excel", "action": "close"}) == "Closing Excel"


def test_stop_before_claude_gets_the_task(run):
    async def scenario(app):
        look = app.desktop.look
        app.desktop.look = lambda: (time.sleep(1), look())[1]
        task = asyncio.create_task(app.command("Do a task"))
        await asyncio.sleep(0.4)
        await app.command("Stop")
        await asyncio.wait_for(task, 5)
        assert app.idle.is_set()
        app.desktop.look = look
        await app.command("Do another task")
        await asyncio.wait_for(app.idle.wait(), 10)

    model = run([say("Done.")], scenario)
    assert len(model.requests) == 1
    assert "Do another task" in json.dumps(asked(model.requests[0]))


def test_without_a_window_claude_hears_that_it_cannot_draw(run):
    async def scenario(app):
        await app.command("Circle the clock")
        await app.idle.wait()

    model = run([call("annotate", marks=[{"shape": "circle", "at": [5, 5], "to": [50, 50]}]),
                 say("I cannot draw here.")], scenario)
    answer = results(model.requests[1])[-1]
    assert answer["is_error"] and "cannot draw" in json.dumps(answer)
