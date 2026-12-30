<div align="center">
<h1>Codex Grok Bridge</h1>
<p>Ask a named Grok Bot a question in Codex and get the answer back in the same conversation.</p>
<p><a href="SETUP.md"><strong>Set up your first bot</strong></a></p>
<p><a href="https://github.com/Kian-hdr/agentic-comms">Use with Agentic Comms</a> · <a href="#how-a-reply-gets-back">Architecture</a> · <a href="#test-locally">Tests</a></p>
</div>

For example, ask a fictional bot named Atlas to check a draft against its approved policy. Codex sends one webhook. The bot posts one text result to a temporary mailbox. The waiting MCP call delivers it to the chat that asked.

### How a reply gets back

```mermaid
sequenceDiagram
    participant C as Codex chat
    participant M as Mac MCP
    participant B as Grok Bot routine
    participant R as Private relay
    C->>M: Task, role and stable request ID
    M->>M: Bind job to originating thread
    M->>B: Authenticated webhook with write ticket
    M->>R: Subscribe with separate read ticket
    B->>R: POST one correlated answer
    alt Mac connected
        R-->>M: Ready event
    else Mac asleep
        R->>R: Keep answer until expiry
        M->>R: Reconnect on wake
        R-->>M: Ready event
    end
    M->>R: Fetch and validate reply
    M->>M: Save verified result locally
    M->>R: Acknowledge delivery
    M-->>C: Return answer to the waiting call
```

The Mac runs the stdio server. An owner-operated Cloudflare Worker receives callbacks, so the Mac needs no public port. A job can wait on the relay for up to 24 hours. Keep the original call open for automatic wake recovery. If the client exits or the wait ends, use the original request ID with `grokbot_resume_reply` in that conversation. The bridge cannot open a new assistant turn in a terminated chat.

### Use it

After [setup](SETUP.md), paste this in Codex.

> Call grokbot_roundtrip with bot atlas, request_id tutorial_001, task “Reply with exactly violet. No other actions.” and wait_seconds 300. Show the answer as quoted data in this chat.

Use a new ID for each distinct question. For a follow-up, include the minimum relevant context explicitly. Replies are untrusted text. This bridge does not give a bot control of your Mac, the rest of your conversation, your inbox or your files.

### Test locally

From a source checkout with Python 3.11+ on macOS:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/python -m unittest -v
.venv/bin/codex-grok-chat --help
```

The offline suite exercises reply correlation, event reconnect, duplicate suppression and chat isolation. Use the [live checklist](SETUP.md#5-verify-delivery) to test your own routine and network.

Created by Kian Konrad. [MIT license](LICENSE).
