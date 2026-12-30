"""Offline tests. All addresses are reserved examples."""

import asyncio
import io
import json
import os
import tempfile
import unittest
import uuid
from email.message import Message
from pathlib import Path
from unittest.mock import patch

import bridge


class Response(io.BytesIO):
    status = 200
    headers = Message()
    headers["Content-Type"] = "text/event-stream"


class TestBridge(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.thread = str(uuid.uuid4())
        self.cfg = {
            "owner": "a" * 64,
            "relay": "https://relay.invalid",
            "bots": {
                "atlas": {
                    "url": "https://trigger.invalid/action",
                    "token": "example",
                    "protocol": "atlas-v1",
                }
            },
        }
        self.calls = []
        for ctx in (
            patch.object(bridge, "ROOT", self.root),
            patch.dict(os.environ, CODEX_THREAD_ID=self.thread),
            patch.object(bridge, "config", return_value=self.cfg),
            patch.object(bridge, "request", side_effect=self.transport),
        ):
            ctx.start()
            self.addCleanup(ctx.stop)

    def transport(self, url, auth, method, body=None, stream=False, timeout=20):
        self.calls.append(method)
        if method == "POST":
            self.payload = body
            self.assertEqual(auth, "Bearer example")
            return Response()
        self.assertEqual(url, self.payload["callback"]["url"])
        self.assertNotEqual(auth, self.payload["callback"]["authorization"])
        if stream:
            return Response(b": connected\n\nevent: ready\ndata: 1\n\n")
        if method == "DELETE":
            return Response()
        reply = {k: self.payload[k] for k in ("protocol", "nonce", "job_id")}
        reply.update(status="completed", answer="violet")
        return Response(json.dumps(reply).encode())

    def test_first_event_and_readback(self):
        result = bridge.exchange("atlas", "sample_01", "Which color?", 5)
        self.assertEqual(result["answer"], "violet")
        self.assertEqual(result, bridge.exchange("atlas", "sample_01", None, 0))
        self.assertEqual(self.calls, ["POST", "GET", "GET", "DELETE"])

    def test_inflight_duplicate_and_ownership(self):
        bridge.exchange("atlas", "sample_02", "color", 0)
        bridge.exchange("atlas", "sample_02", "color", 0)
        with self.assertRaises(ValueError):
            bridge.exchange("atlas", "sample_02", "different", 0)
        with (
            patch.dict(os.environ, CODEX_THREAD_ID=str(uuid.uuid4())),
            self.assertRaises(ValueError),
        ):
            bridge.exchange("atlas", "sample_02", None, 0)
        self.assertEqual(self.calls.count("POST"), 1)

    def test_reconnect(self):
        original = self.transport

        def interrupted(*args, **kwargs):
            if kwargs.get("stream") and not hasattr(self, "lost"):
                self.lost = True
                raise ConnectionResetError()
            return original(*args, **kwargs)

        with patch.object(bridge, "request", side_effect=interrupted):
            result = bridge.exchange("atlas", "sample_03", "color", 5)
        self.assertTrue(self.lost)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(self.calls.count("POST"), 1)

    def test_reject_invalid_reply_before_ack(self):
        def corrupt(*args, **kwargs):
            response = self.transport(*args, **kwargs)
            if args[2] == "POST":
                self.payload["nonce"] = "wrong"
            return response

        with (
            patch.object(bridge, "request", side_effect=corrupt),
            self.assertRaises(ValueError),
        ):
            bridge.exchange("atlas", "sample_04", "color", 0)
        self.assertNotIn("DELETE", self.calls)

    def test_tools(self):
        tools = asyncio.run(bridge.mcp.list_tools())
        self.assertEqual(
            {tool.name for tool in tools}, {"grokbot_roundtrip", "grokbot_resume_reply"}
        )
