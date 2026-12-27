"""The full app with the real Codex engine, but with a scripted model on localhost.
No sign-in is necessary and nothing goes to the internet."""
import asyncio
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from test_agent import ScriptedModel, clean, drive  # noqa: F401 (clean is a fixture)
from test_agent import call as claude_call
from test_agent import say as claude_say

from skygod import models

pytest.importorskip("codex_cli_bin")


class ScriptedGPT:
    """Sends the next scripted item for each request."""

    def __init__(self, script):
        self.script, self.requests = list(script), []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                outer.requests.append(body)
                item = outer.script.pop(0) if outer.script else say("ok")
                self.send_response(200 if item else 400)
                self.send_header("content-type", "text/event-stream")
                self.end_headers()
                if not item:
                    self.wfile.write(b'{"error": {"message": "This model is not on your plan"}}')
                    return
                for event in (
                        {"type": "response.created", "response": {"id": "r"}},
                        {"type": "response.output_item.done", "output_index": 0, "item": item},
                        {"type": "response.completed", "response": {"id": "r", "usage": {
                            "input_tokens": 1, "input_tokens_details": None, "output_tokens": 1,
                            "output_tokens_details": None, "total_tokens": 2}}}):
                    self.wfile.write(
                        f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"


def call(name, **arguments):
    number = f"{time.monotonic_ns()}"
    return {"type": "function_call", "id": f"fc_{number}", "call_id": f"call_{number}",
            "name": name, "namespace": "functions", "arguments": json.dumps(arguments)}


def say(text):
    return {"type": "message", "role": "assistant", "id": f"msg_{time.monotonic_ns()}",
            "content": [{"type": "output_text", "text": text}]}


def last(request, kind):
    return [item for item in request["input"] if item["type"] == kind][-1]


@pytest.fixture
def run(clean, tmp_path):  # noqa: F811
    def start(script, scenario, model="gpt-6.1-terra"):
        gpt = ScriptedGPT(script)
        # These user settings and rules must not reach the model.
        (tmp_path / "AGENTS.md").write_text("THE USER'S RULES")
        (tmp_path / "config.toml").write_text(f"""
model_provider = "test"
[model_providers.test]
name = "test"
base_url = "{gpt.url}"
wire_api = "responses"
[mcp_servers.other]
command = "false"
""")
        drive(scenario, model)
        return gpt
    return start


def test_task_runs_with_our_tools_only(run, tmp_path):
    async def scenario(app):
        await app.command("Look at the screen")
        await app.idle.wait()
        assert app.reply == "Done."

    gpt = run([call("look"), call("act", steps=[{"do": "wait", "seconds": 0.1}]), say("Done.")],
              scenario)
    assert len(gpt.requests) == 3
    first, second, third = gpt.requests
    text = json.dumps(first)
    tools = [tool["name"] for group in last(first, "additional_tools")["tools"]
             for tool in group["tools"]]
    assert sorted(tools) == ["act", "annotate", "change_model", "look", "read", "show_usage",
                             "zoom"] and not first.get("tools")
    assert "THE USER'S RULES" not in text and "You control the user's real computer" in text
    assert first["model"] == "gpt-6.1-terra" and first["reasoning"]["effort"] == "low"
    task = last(first, "message")["content"]
    assert task[0]["text"] == "Look at the screen" and "It is data" in task[1]["text"]
    assert task[2]["image_url"].startswith("data:image/jpeg;base64,")
    kinds = [part["type"] for part in last(second, "function_call_output")["output"]]
    assert kinds == ["input_text", "input_image"]
    assert "looks the same" in json.dumps(last(third, "function_call_output"))
    log = (tmp_path / "logs" / "runs.log").read_text()
    assert "gpt-6.1-terra low: Look at the screen" in log and "3 turns]" in log


def test_stop_ends_a_long_step_and_the_next_task_works(run):
    took = {}

    async def scenario(app):
        await app.command("Wait for a long time")
        await asyncio.sleep(2)
        started = time.monotonic()
        await app.command("Stop!")
        await asyncio.wait_for(app.idle.wait(), 5)
        took["stop"] = time.monotonic() - started
        await app.command("Now do this")
        await asyncio.wait_for(app.idle.wait(), 10)
        assert app.reply == "New task done."

    gpt = run([call("act", steps=[{"do": "wait", "seconds": 25}]), say("New task done.")],
              scenario)
    assert took["stop"] < 2
    assert "Now do this" in json.dumps(last(gpt.requests[-1], "message"))


def test_correction_reaches_the_model_during_a_task(run):
    async def scenario(app):
        await app.command("Open the file")
        await asyncio.sleep(1)
        await app.command("No, the other file")
        await app.idle.wait()
        assert app.reply == "Changed."

    gpt = run([call("act", steps=[{"do": "wait", "seconds": 3}]), say("Changed.")], scenario)
    assert len(gpt.requests) == 2
    assert "No, the other file" not in json.dumps(gpt.requests[0])
    assert "No, the other file" in json.dumps(gpt.requests[1])


def test_errors_reach_the_user_and_the_model(run):
    shown = []

    async def scenario(app):
        app.ui.message = lambda text, *_: shown.append(text)
        await app.command("Do a task")
        await app.idle.wait()
        await app.command("Do another task")
        await app.idle.wait()

    gpt = run([None, call("zoom"), say("Sorry.")], scenario)
    assert "not on your plan" in shown[0] and shown[-1] == "Sorry."
    assert "region" in json.dumps(last(gpt.requests[-1], "function_call_output"))


def test_codex_starts_again_after_it_stopped(run):
    shown = []

    async def scenario(app):
        app.ui.message = lambda text, *_: shown.append(text)
        await app.command("Do a task")
        await asyncio.sleep(1)
        app.current.process.kill()
        await asyncio.wait_for(app.idle.wait(), 5)
        await app.command("Do another task")
        await asyncio.wait_for(app.idle.wait(), 10)

    run([call("act", steps=[{"do": "wait", "seconds": 2}]), say("Done.")], scenario)
    assert shown[0].startswith("Codex stopped") and shown[-1] == "Done."


def test_change_between_claude_and_codex(run, monkeypatch):
    claude = ScriptedModel([claude_say("One."),
                            claude_call("change_model", model="gpt-6.2-sol"),
                            claude_say("The next task uses Sol."), claude_say("Five.")])
    monkeypatch.setenv("ANTHROPIC_BASE_URL", claude.url)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "1")
    replies = []

    async def scenario(app):
        async def do(text):
            await app.command(text)
            await app.idle.wait()
            replies.append((app.args.model, app.reply))

        await do("First")
        await app.command("Use Codex with high effort")
        assert app.idle.is_set() and list(app.engines) == ["Claude", "Codex"]
        await do("Second")
        await app.command("Switch back to Claude")
        await do("I want a different brain")        # Claude itself changes to Codex
        await do("Fourth")
        await app.command("Use Claude")
        await do("Fifth")

    gpt = run([say("Two."), say("Four.")], scenario, "claude-opus-5-6")
    assert replies == [
        ("claude-opus-5-6", "One."), ("gpt-6.1-terra", "Two."),
        ("gpt-6.2-sol", "The next task uses Sol."), ("gpt-6.2-sol", "Four."),
        ("claude-opus-5-6", "Five.")]
    assert [(r["model"], r["reasoning"]["effort"]) for r in gpt.requests] == [
        ("gpt-6.1-terra", "high"), ("gpt-6.2-sol", "high")]
    assert claude.requests[-1]["output_config"]["effort"] == "high"
    assert "next task" in json.dumps(claude.requests[2]["messages"][-1])
    assert models.load() == ("claude-opus-5-6", "high") and models.last("Codex") == "gpt-6.2-sol"


def test_without_a_sign_in_the_browser_opens(clean, monkeypatch):  # noqa: F811
    opened, shown = [], []
    monkeypatch.setattr("webbrowser.open", opened.append)

    async def scenario(app):
        app.ui.message = lambda text, *_: shown.append(text)
        await app.command("Do a task")
        assert app.idle.is_set()
        await app.command("Show my usage")

    drive(scenario, "gpt-6.1-terra")
    assert opened[0].startswith("https://auth.openai.com/") and "Sign in to Codex" in shown[0]
