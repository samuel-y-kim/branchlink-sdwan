#!/usr/bin/env python3
"""Lets an AI assistant ask the failure simulator about this network, over the Model Context Protocol (stdin/stdout, no dependencies).
The assistant writes the sentences; every path and result comes from the rendered FortiGate configs, not from the model's guess.
Read only: it cannot change a config, a file or a device.
    claude mcp add branchlink -- python3 /path/to/branchlink-sdwan/assistant/server.py"""
import json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import simulate

NOTE = "Simulated from the rendered configs, after the network settles. Not a measurement and not a device test."
DEVS, DC = simulate.load()
SITES = sorted(simulate.HOST)
PORTS = {"internet": "port1", "mpls": "port3", "lan": "port2"}
PARTS = sorted([n for n in DEVS if DEVS[n].is_hub] + [f"{n} {w}" for n in DEVS for w in PORTS])
APPS = {"business": ("corp", simulate.HOST, "0x00"), "voice": ("voice", simulate.VOICE, "0xb8")}


def network(failed):
    unknown = [f for f in failed if f not in PARTS]
    if unknown:
        raise ValueError(f"unknown part: {', '.join(map(str, unknown))}. Choose from: {', '.join(PARTS)}")
    return simulate.Network(DEVS, DC, frozenset(f"{f.split()[0]}:{PORTS[f.split()[1]]}" if " " in f else f for f in failed))


def flow(net, site, app, to):
    seg, hosts, tos = APPS[app]; dst = simulate.DC if to == "dc" else hosts[to]
    result, path = net.trace(site, seg, hosts[site], dst, tos)
    out = dict(traffic=f"{app} from {site} to {to}", result=result, path=path)
    if result == "delivered":
        out["first_link"] = net.egress(net.devs[site], simulate.ip.ip_address(dst), tos)[1]
    return out


def describe():
    return dict(hubs=[n for n in DEVS if DEVS[n].is_hub], branches=SITES, data_center=[str(p) for p in DC], parts_that_can_fail=PARTS, applications=list(APPS))


def what_if(failed):
    net = network(failed)
    broken = simulate.examine(net)
    return dict(failed=failed, flows=[flow(net, s, a, "dc") for s in SITES for a in APPS] + [flow(net, SITES[0], "business", SITES[1])],
                design_rules_broken=broken or "none", note=NOTE)


def trace(site, to, app="business", failed=()):
    if site not in SITES or to not in [*SITES, "dc"] or site == to or app not in APPS:
        raise ValueError(f"site: {SITES}, to: {[*SITES, 'dc']} (not the same site), app: {list(APPS)}")
    return dict(flow(network(failed), site, app, to), failed=list(failed), note=NOTE)


FAILED = {"type": "array", "items": {"type": "string", "enum": PARTS}, "description": "Parts that are down, all at the same time"}
TOOLS = {
    "describe_network": (describe, "Sites, networks, applications and the parts that can fail", {}, []),
    "what_if": (what_if, "Fail one or more parts together and see where each application's traffic goes", {"failed": FAILED}, ["failed"]),
    "trace": (trace, "Follow one application's traffic from a branch, with optional failures",
              {"site": {"type": "string", "enum": SITES}, "to": {"type": "string", "enum": [*SITES, "dc"]}, "app": {"type": "string", "enum": list(APPS)}, "failed": FAILED}, ["site", "to"])}


def handle(msg):
    method, p = msg.get("method"), msg.get("params") or {}
    if method == "initialize":
        return dict(protocolVersion=p.get("protocolVersion", "2025-06-18"), capabilities={"tools": {}}, serverInfo=dict(name="branchlink", version="1.0"))
    if method == "ping":
        return {}
    if method == "tools/list":
        return dict(tools=[dict(name=n, description=d, inputSchema=dict(type="object", properties=props, required=req, additionalProperties=False), annotations=dict(readOnlyHint=True)) for n, (_, d, props, req) in TOOLS.items()])
    if method == "tools/call":
        if p.get("name") not in TOOLS:
            raise LookupError(f"unknown tool {p.get('name')}")
        try:
            return dict(content=[dict(type="text", text=json.dumps(TOOLS[p["name"]][0](**(p.get("arguments") or {})), indent=1))])
        except (ValueError, TypeError) as e:
            return dict(content=[dict(type="text", text=str(e))], isError=True)
    raise NotImplementedError(method)


def main():
    for line in sys.stdin:
        if not line.strip():
            continue
        reply = dict(jsonrpc="2.0", id=None)
        try:
            msg = json.loads(line)
            if "id" not in msg:
                continue                    # a notification gets no answer
            reply["id"] = msg["id"]; reply["result"] = handle(msg)
        except ValueError:
            reply["error"] = dict(code=-32700, message="not valid JSON")
        except NotImplementedError as e:
            reply["error"] = dict(code=-32601, message=f"method not found: {e}")
        except LookupError as e:
            reply["error"] = dict(code=-32602, message=str(e))
        print(json.dumps(reply), flush=True)


if __name__ == "__main__":
    main()
