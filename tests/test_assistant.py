"""The AI tool must give the simulator's answers, refuse nonsense, and work with a real MCP client."""
import asyncio, json, pathlib, subprocess, sys
import pytest

SERVER = str(pathlib.Path(__file__).resolve().parents[1] / "assistant/server.py")


def ask(*messages):
    text = "\n".join(m if isinstance(m, str) else json.dumps(dict(jsonrpc="2.0", **m)) for m in messages)
    r = subprocess.run([sys.executable, SERVER], input=text + "\n", capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and not r.stderr, r.stderr
    return [json.loads(x) for x in r.stdout.splitlines()]


def call(name, **arguments):
    r = ask(dict(id=1, method="tools/call", params=dict(name=name, arguments=arguments)))[0]["result"]
    return r.get("isError", False), r["content"][0]["text"]


def test_a_failed_link_moves_voice_to_the_other_one():
    first = lambda *f: json.loads(call("trace", site="br1", to="dc", app="voice", failed=list(f))[1])["first_link"]
    assert first() == "mpls-hub" and first("br1 mpls") == "inet-hub" and first("hub") == "mpls-hub2"


def test_losing_both_links_is_reported_as_an_outage():
    flows = {f["traffic"]: f["result"] for f in json.loads(call("what_if", failed=["br1 internet", "br1 mpls"])[1])["flows"]}
    assert flows["voice from br1 to dc"].startswith("dropped") and flows["voice from br2 to dc"] == "delivered"


@pytest.mark.parametrize("name,arguments", [("what_if", dict(failed=["br9 mpls"])), ("trace", dict(site="br1", to="br1")), ("trace", dict(site="br1")), ("what_if", dict(failed=[], extra=1))])
def test_bad_input_is_an_error_not_an_answer(name, arguments):
    assert call(name, **arguments)[0]


def test_protocol_edges():
    r = ask(dict(method="notifications/initialized"), "not json", dict(id=2, method="nope"), dict(id=3, method="tools/call", params=dict(name="reboot")), dict(id=4, method="ping"))
    assert [x.get("error", {}).get("code") for x in r] == [-32700, -32601, -32602, None]


def test_with_the_official_client():
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def go():
        async with stdio_client(StdioServerParameters(command=sys.executable, args=[SERVER])) as (r, w), ClientSession(r, w) as s:
            await s.initialize()
            names = {t.name for t in (await s.list_tools()).tools}
            return names, (await s.call_tool("what_if", {"failed": ["hub"]})).content[0].text
    names, text = asyncio.run(go())
    assert names == {"describe_network", "what_if", "trace"} and '"design_rules_broken": "none"' in text
