"""Run the installed MCP in the calling Codex terminal with its original identity."""

import argparse
import asyncio
import json
import os
import sys
import uuid
from datetime import timedelta
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def run(args):
    thread = str(uuid.UUID(os.environ["CODEX_THREAD_ID"]))
    params = StdioServerParameters(
        command=str(Path(sys.executable).with_name("codex-grok-bridge")),
        env={"CODEX_THREAD_ID": thread},
    )
    values = {"bot": args.bot, "request_id": args.request_id, "wait_seconds": args.wait}
    tool = "grokbot_resume_reply"
    if not args.resume:
        values["task"] = sys.stdin.read(12001).strip()
        tool = "grokbot_roundtrip"
    async with (
        stdio_client(params) as pipes,
        ClientSession(
            *pipes, read_timeout_seconds=timedelta(seconds=args.wait + 75)
        ) as client,
    ):
        await client.initialize()
        response = await client.call_tool(tool, values)
        if response.isError:
            raise ValueError("MCP refused the call.")
        result = json.loads(response.content[0].text)
        if result["bot"] != args.bot or result["same_thread"] is not True:
            raise ValueError("Unexpected result.")
        print(json.dumps(result))
        return 0 if result["status"] == "completed" else 3


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bot")
    parser.add_argument("request_id")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--wait", type=int, default=600)
    args = parser.parse_args()
    try:
        return asyncio.run(run(args))
    except Exception:  # noqa: BLE001 - keep transport details private
        print(
            "Check the original Codex terminal and request. Never repeat uncertain delivery.",
            file=sys.stderr,
        )
        return 2
