# Ask the network "what if"

An AI assistant is good at explaining, and bad at knowing where packets go. So the assistant does not guess here: it asks the failure simulator, which reads the rendered FortiGate configs.

`server.py` speaks the [Model Context Protocol](https://modelcontextprotocol.io) and needs no packages beyond the project's own.

```bash
claude mcp add branchlink -- python3 /path/to/branchlink-sdwan/assistant/server.py
```

| Tool | Example question |
|---|---|
| `what_if` | "We lose MPLS at branch 1 and hub 1 is in maintenance. Who is affected?" |
| `trace` | "Which link does voice from branch 2 use when hub 1 is off?" |
| `describe_network` | "What can fail in this design?" |

**Limits, on purpose:** read only, so it cannot change a config, a file or a device. A part that does not exist gives an error, not an answer. Every answer says that it is simulated.

Tested with the official MCP client in CI (`tests/test_assistant.py`): voice moves to the other link, both links down is reported as an outage, bad input is refused. The tests check the tool. How well a given
AI model explains the answer is not tested.
