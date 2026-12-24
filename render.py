#!/usr/bin/env python3
"""Render every FortiGate config, the monitoring rules and the low-level design tables from sot.yml.
    python3 render.py            write build/*.conf, monitoring/*.yml and docs/LLD.md
    python3 render.py --check    fail if the files on disk differ from what sot.yml produces (CI)"""
import ipaddress, pathlib, sys
import jinja2, yaml

ROOT = pathlib.Path(__file__).resolve().parent


def dotted(p):
    n = ipaddress.ip_network(p)
    return f"{n.network_address} {n.netmask}"


MAX_BRANCHES = 32   # each transport /24 holds 64 tunnel /30s: 32 for each hub


def model(sot):
    """Expand sot.yml into one dict per device: tunnels, SLA peers, SD-WAN rules, route policy."""
    dc, branches, trans = sot["dc"], sot["branches"], sot["transports"]
    if len(branches) > MAX_BRANCHES or len(sot["hubs"]) > 2:
        raise SystemExit("the overlay plan holds 32 branches and 2 hubs")
    nets = lambda x: [x["corp"]["lan"], x["voice"]["lan"], x["loopback"] + "/32"]   # guest is never advertised
    hubs = [dict(h, is_hub=True, asn=dc["asn"], corp=dict(dc["corp"], ip=h["corp_ip"]), voice=dict(dc["voice"], ip=h["voice_ip"]),
                 tunnels=[], peers=[], rules=[]) for h in sot["hubs"]]
    br = [dict(b, is_hub=False, tunnels=[], peers=[], rules=[]) for b in branches]
    links, old = [], sot.get("legacy", [])
    for n in old:                  # a branch that has moved must not stay on the list
        if any(ipaddress.ip_network(n).overlaps(ipaddress.ip_network(x)) for b in branches for x in nets(b)):
            raise SystemExit(f"legacy network {n} belongs to a branch that has moved")
    dc_routes = dc["prefixes"] + old
    for h in hubs:
        h["prefix_lists"] = {f"FROM-{b['name'].upper()}": nets(b) for b in branches}
        h["prefix_lists"].update({"TO-BRANCHES": nets(h) + dc_routes + [n for b in branches for n in nets(b)],
                                  "BGP-TO-OSPF": [n for b in branches for n in nets(b)], "DC-PREFIXES": dc_routes})
    for s in br:
        dc_side = [dc["corp"]["lan"], dc["voice"]["lan"], *[h["loopback"] + "/32" for h in hubs], *dc_routes]
        s["prefix_lists"] = {"FROM-HUB": dc_side + [n for x in branches if x["name"] != s["name"] for n in nets(x)], "TO-HUB": nets(s)}
    for hi, h in enumerate(hubs):
        for i, s in enumerate(br):
            at_hub, at_br = {}, {}
            for t in trans:
                a, z = list(list(ipaddress.ip_network(t["overlay"]).subnets(new_prefix=30))[hi * MAX_BRANCHES + i].hosts())
                suffix = "" if hi == 0 else f"_{h['name']}"
                psk = f"__PSK_{t['name']}_{s['name']}{suffix}__".upper()
                for me, far, mine, his, ids, pol in ((h, s, a, z, at_hub, (f"FROM-{s['name'].upper()}", "TO-BRANCHES")), (s, h, z, a, at_br, ("FROM-HUB", "TO-HUB"))):
                    ids[t["name"]] = len(me["tunnels"]) + 1
                    me["tunnels"].append(dict(id=ids[t["name"]], name=f"{t['name']}-{far['name']}", port=t["port"], remote_gw=far["underlay"][t["name"]],
                                              local_ip=mine, peer_ip=his, peer_asn=far["asn"], psk=psk, map_in=pol[0], map_out=pol[1]))
                links.append(dict(hub=h["name"], branch=s["name"], transport=t["name"], net=f"{ipaddress.ip_address(int(a) - 1)}/30", hub_ip=a, branch_ip=z))
            h["peers"].append(dict(name=s["name"], loopback=s["loopback"], members=list(at_hub.values())))
            s["peers"].append(dict(name=h["name"], loopback=h["loopback"], members=list(at_br.values())))
            # A branch gets one rule per hub, preferred hub first. The next hub's rule is used only when no tunnel to the
            # first hub is alive. Mixing hubs in one rule would move a session to a firewall that has no state for it.
            for app in sot["apps"]:
                tos = app.get("dscp_tos")
                h["rules"].append(dict(name=f"{app['name']}-{s['name']}", tos=tos, dst=[f"site-{s['name']}"], peer=s["name"], members=[at_hub[x] for x in app["prefer"]]))
                s["rules"].append(dict(name=f"{app['name']}-{h['name']}", tos=tos, dst=["site-dc"] + [f"site-{x['name']}" for x in branches if x["name"] != s["name"]],
                                       peer=h["name"], members=[at_br[x] for x in app["prefer"]]))
    return hubs + br, links


def lld(sot, sites, links):
    o = ["# Low-level design (generated)", "", "Generated from `sot.yml` by `render.py`. Change the source file, not this page.", "", "## Sites", "",
         "| Site | ASN | Router ID | Corp VLAN | Voice VLAN | Guest uplink | " + " | ".join(f"{t['name']} ({t['port']})" for t in sot["transports"]) + " |", "|---|---|---|---|---|---|" + "---|" * len(sot["transports"])]
    o += [f"| {s['name']} | {s['asn']} | {s['loopback']} | {s['corp']['lan']} | {s['voice']['lan']} | {s.get('guest_uplink', '-')} | " + " | ".join(s["underlay"][t["name"]] for t in sot["transports"]) + " |" for s in sites]
    o += ["", "## Segments", "", "| Segment | VLAN | VRF | Reaches |", "|---|---|---|---|"]
    o += [f"| {k} | {v['vlan']} | {v['vrf']} | {'Internet only, through its own uplink with NAT' if v['vrf'] else 'All sites, data center, internet with NAT'} |" for k, v in sot["segments"].items()]
    o += ["", "## Overlay tunnels", "", "| Hub | Branch | Transport | Subnet | Hub IP | Branch IP |", "|---|---|---|---|---|---|"]
    o += [f"| {l['hub']} | {l['branch']} | {l['transport']} | {l['net']} | {l['hub_ip']} | {l['branch_ip']} |" for l in links]
    o += ["", "## SD-WAN rules", "", "| Site | Rule | Match ToS | SLA probe | Tunnel order |", "|---|---|---|---|---|"]
    for s in sites:
        nm = {t["id"]: t["name"] for t in s["tunnels"]}
        o += [f"| {s['name']} | {r['name']} | {r['tos'] or 'any'} | sla-{r['peer']} | {' → '.join(nm[m] for m in r['members'])} |" for r in s["rules"]]
    o += ["", "## Route policy", "", "| Site | Prefix list / route map | Permits |", "|---|---|---|"]
    for s in sites:
        o += [f"| {s['name']} | {k} | {', '.join(v)} |" for k, v in s["prefix_lists"].items()]
    return "\n".join(o) + "\n"


def outputs(sot=None):
    sot = sot or yaml.safe_load((ROOT / "sot.yml").read_text())
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(ROOT / "templates"), trim_blocks=True, undefined=jinja2.StrictUndefined, keep_trailing_newline=True)
    env.filters.update(dotted=dotted, mask=lambda p: str(ipaddress.ip_network(p).netmask), host=lambda p, n: str(ipaddress.ip_network(p)[n]))
    sites, links = model(sot)
    tpl = env.get_template("fortigate.conf.j2")
    out = {f"build/{s['name']}.conf": tpl.render(**sot, s=s, lan_sites=[dict(sot["dc"], name="dc"), *sot["branches"]]) for s in sites}
    out["docs/LLD.md"] = lld(sot, sites, links)
    menv = jinja2.Environment(loader=env.loader, trim_blocks=True, undefined=jinja2.StrictUndefined, keep_trailing_newline=True, variable_start_string="[[", variable_end_string="]]")
    for f in ("prometheus.yml", "alerts.yml"):
        out[f"monitoring/{f}"] = menv.get_template(f + ".j2").render(**sot, sites=sites)
    return sot, sites, out


if __name__ == "__main__":
    _, _, out = outputs()
    stale = [f for f, t in out.items() if not (ROOT / f).exists() or (ROOT / f).read_text() != t]
    if "--check" in sys.argv:
        print("stale: " + ", ".join(stale) if stale else "all rendered files are current")
        sys.exit(bool(stale))
    (ROOT / "build").mkdir(exist_ok=True)
    (ROOT / "monitoring").mkdir(exist_ok=True)
    for f, t in out.items():
        (ROOT / f).write_text(t)
    print("rendered", ", ".join(out))
