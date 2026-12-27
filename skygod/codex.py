"""The Codex engine: one thread of OpenAI's Codex, through its app server.

The app server reads and writes one JSON message on each line. Its documents are at
https://learn.chatgpt.com/docs/app-server. The fields for our own tools are experimental there, so
requirements.txt names the exact version of Codex."""
import asyncio
import itertools
import json
import webbrowser
from asyncio.subprocess import PIPE
from contextlib import suppress


class Codex:
    name = "Codex"

    def __init__(self, app):
        self.app = app
        self.ready = asyncio.Event()
        self.tools = {name: (about, schema, work) for name, about, schema, work in app.tools()}
        self.numbers, self.answers = itertools.count(1), {}     # our requests; the open ones
        self.calls = set()                      # the tool calls that run now
        self.thread = self.turn = None          # the turn is Codex's work on one task
        self.replies = 0                        # of the model, in this turn
        self.signed_in = False

    async def run(self):
        """Work until Codex ends or the app cancels this."""
        try:
            from codex_cli_bin import bundled_codex_path
        except ImportError:
            raise RuntimeError("Codex is not installed. Run: .venv\\Scripts\\python -m pip install "
                               "-r requirements.txt") from None
        self.process = await asyncio.create_subprocess_exec(
            str(bundled_codex_path()), "app-server", stdin=PIPE, stdout=PIPE,
            limit=50_000_000)                   # pictures are large
        reader = asyncio.create_task(self.read())
        try:
            await self.start()
            self.ready.set()
            await reader
        finally:
            reader.cancel()
            for call in self.calls:
                call.cancel()
            self.process.stdin.close()          # Codex then ends
            try:
                await asyncio.wait_for(self.process.wait(), 2)
            except asyncio.TimeoutError:
                self.process.kill()

    async def start(self):
        from .app import SYSTEM_PROMPT
        await self.request("initialize", {
            "clientInfo": {"name": "skygod", "title": "SkyGod", "version": "1"},
            "capabilities": {"experimentalApi": True}})
        self.write({"method": "initialized"})
        answer = await self.request("thread/start", {
            "model": self.app.args.model,
            # No shell or file tools, and nothing from the user's Codex settings: only the screen.
            "isolatedDynamicTools": True, "environments": [],
            "ephemeral": True,                  # keep no transcript on disk
            "baseInstructions": SYSTEM_PROMPT, "developerInstructions": "",
            "dynamicTools": [
                {"type": "function", "name": name, "description": about, "inputSchema": schema}
                for name, (about, schema, _) in self.tools.items()]})
        if not answer.get("isolatedDynamicTools"):
            raise RuntimeError("This version of Codex cannot work without its shell tools")
        self.thread = answer["thread"]["id"]

    # ---- messages ----
    def write(self, message):
        self.process.stdin.write(json.dumps(message).encode() + b"\n")

    async def request(self, method, params, seconds=30):
        number = next(self.numbers)
        self.answers[number] = answer = asyncio.get_running_loop().create_future()
        try:
            self.write({"id": number, "method": method, "params": params})
            return await asyncio.wait_for(answer, seconds)
        except asyncio.TimeoutError:
            raise RuntimeError(f"Codex did not answer ({method})") from None
        finally:
            del self.answers[number]

    async def read(self):
        try:
            while line := await self.process.stdout.readline():
                message = json.loads(line)
                method, params = message.get("method"), message.get("params") or {}
                if method and "id" in message:
                    call = asyncio.create_task(self.serve(message["id"], method, params))
                    self.calls.add(call)
                    call.add_done_callback(self.calls.discard)
                elif method:
                    self.notice(method, params)
                elif (answer := self.answers.get(message["id"])) and not answer.done():
                    if "error" in message:
                        answer.set_exception(RuntimeError(message["error"]["message"]))
                        continue
                    result = message["result"]
                    if "turn" in result:        # note it now: the next line can already end it
                        self.turn, self.replies = result["turn"]["id"], 0
                    answer.set_result(result)
        finally:
            for answer in self.answers.values():
                if not answer.done():
                    answer.set_exception(RuntimeError("Codex stopped"))

    async def serve(self, number, method, params):
        """Codex calls one of our tools. It gets no other permission."""
        if method != "item/tool/call" or params["tool"] not in self.tools:
            self.write({"id": number, "error": {"code": -32601, "message": "not available"}})
            return
        self.app.busy()
        try:
            text, jpeg, ok = await self.tools[params["tool"]][2](params["arguments"] or {})
        except Exception as error:              # such as an argument that is missing
            text, jpeg, ok = f"{type(error).__name__}: {error}", None, False
        content = [{"type": "inputText", "text": text}] if text else []
        if jpeg:
            content.append({"type": "inputImage", "imageUrl": f"data:image/jpeg;base64,{jpeg}"})
        self.write({"id": number, "result": {"success": ok, "contentItems": content}})

    def notice(self, method, params):
        if method == "item/completed" and params["item"]["type"] == "agentMessage":
            if params["item"]["text"].strip():
                self.app.heard(params["item"]["text"])
        elif method == "thread/tokenUsage/updated":     # comes after each reply of the model
            self.replies += 1
        elif method == "turn/completed" and params["turn"]["id"] == self.turn:
            turn, self.turn = params["turn"], None
            error = turn.get("error")
            self.app.ended((turn.get("durationMs") or 0) / 1000, self.replies,
                           f"Error: {error['message']}" if error else None)
        elif method == "account/login/completed":
            self.signed_in = params["success"]
            self.app.ui.message("Codex is ready. Give the task again." if params["success"] else
                                f"The sign-in did not work: {params.get('error')}", "info", 20)

    # ---- the app calls these ----
    async def update(self):
        """The model and the effort go with each task, so a change needs no message."""

    async def send(self, text, screen=None):
        """A task with the present screen, or a correction."""
        content = [{"type": "text", "text": text}]
        if screen:
            content += [{"type": "text", "text": screen[0]},
                        {"type": "image", "url": f"data:image/jpeg;base64,{screen[1]}"}]
        if self.turn:
            try:
                await self.request("turn/steer", {
                    "threadId": self.thread, "expectedTurnId": self.turn, "input": content})
                return
            except RuntimeError:
                if self.turn:
                    raise                       # else the task ended a moment ago: a new one
        await self.sign_in()
        await self.request("turn/start", {
            "threadId": self.thread, "input": content, "model": self.app.args.model,
            "effort": self.app.args.effort})
        if self.app.desktop.stop.is_set():      # stopped while Codex took the task
            await self.interrupt()

    async def sign_in(self):
        """Use the sign-in of Codex on this computer. If there is none, open the page for it."""
        if self.signed_in:
            return
        account = await self.request("account/read", {})
        self.signed_in = bool(account["account"]) or not account["requiresOpenaiAuth"]
        if not self.signed_in:
            login = await self.request("account/login/start", {"type": "chatgpt"})
            webbrowser.open(login["authUrl"])
            raise RuntimeError("Sign in to Codex on the page in your browser. "
                               "Then give the task again.")

    async def interrupt(self):
        if self.turn:
            with suppress(RuntimeError):        # the turn can end at the same moment
                await self.request("turn/interrupt",
                                   {"threadId": self.thread, "turnId": self.turn})

    async def usage(self):
        return await self.request("account/rateLimits/read", {}, 10)
