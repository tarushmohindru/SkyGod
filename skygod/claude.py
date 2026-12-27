"""The Claude engine: one Claude Code session through the Claude Agent SDK."""
import asyncio

from claude_agent_sdk import (AssistantMessage, ClaudeAgentOptions, ClaudeSDKClient,
                              ResultMessage, TextBlock, create_sdk_mcp_server, tool)

from .desktop import MAX_WAIT


class Claude:
    name = "Claude"

    def __init__(self, app):
        self.app = app
        self.model, self.effort = app.args.model, app.args.effort
        self.ready = asyncio.Event()

    def tool(self, name, description, schema, work):
        async def run(args):
            text, jpeg, ok = await work(args)
            content = [{"type": "text", "text": text}] if text else []
            if jpeg:
                content.append({"type": "image", "data": jpeg, "mimeType": "image/jpeg"})
            return {"content": content, "is_error": not ok}
        return tool(name, description, schema)(run)

    async def run(self):
        """Work until the app cancels this."""
        from .app import SYSTEM_PROMPT
        tools = self.app.tools()
        options = ClaudeAgentOptions(
            model=self.model,
            effort=self.effort,
            system_prompt=SYSTEM_PROMPT,
            tools=[],                     # no shell or file tools: only the screen
            mcp_servers={"desktop": create_sdk_mcp_server(
                "desktop", tools=[self.tool(*t) for t in tools])},
            strict_mcp_config=True,
            allowed_tools=[f"mcp__desktop__{name}" for name, *_ in tools],
            setting_sources=[],           # ignore the user's Claude Code hooks and plugins
            max_buffer_size=20_000_000,   # pictures are large
            # The engine ends a tool call after 60 s, but a download or your answer to a
            # question can take longer. In milliseconds.
            env={"MCP_TOOL_TIMEOUT": str((MAX_WAIT + 600) * 1000)},
            extra_args={"no-session-persistence": None},  # keep no transcript on disk
        )
        async with ClaudeSDKClient(options) as self.client:
            self.ready.set()
            async for message in self.client.receive_messages():
                if isinstance(message, AssistantMessage):
                    self.app.busy()
                    for block in message.content:
                        if isinstance(block, TextBlock) and block.text.strip():
                            self.app.heard(block.text)
                elif isinstance(message, ResultMessage):
                    problem = f"Error: {message.result or message.subtype}"
                    self.app.ended(message.duration_ms / 1000, message.num_turns,
                                   problem if message.is_error else None)

    async def update(self):
        """Change to the chosen model and effort, also during a task."""
        args = self.app.args
        if self.model != args.model:
            await self.client.set_model(args.model)
            self.model = args.model
        if self.effort != args.effort:
            # The Python SDK has no method for this yet; the TypeScript SDK has one.
            await self.client._query._send_control_request(
                {"subtype": "apply_flag_settings", "settings": {"effortLevel": args.effort}},
                timeout=15)
            self.effort = args.effort

    async def send(self, text, screen=None):
        """A task with the present screen, or a correction."""
        if not screen:
            await self.client.query(text)
            return

        async def message():
            yield {"type": "user", "parent_tool_use_id": None, "message": {
                "role": "user", "content": [
                    {"type": "text", "text": text}, {"type": "text", "text": screen[0]},
                    {"type": "image", "source": {
                        "type": "base64", "media_type": "image/jpeg", "data": screen[1]}}]}}
        await self.client.query(message())

    async def interrupt(self):
        await self.client.interrupt()

    async def usage(self):
        # The Python SDK has no method for this request yet; the TypeScript SDK has one.
        return await self.client._query._send_control_request(
            {"subtype": "get_usage", "skip_behaviors": True}, timeout=10)
