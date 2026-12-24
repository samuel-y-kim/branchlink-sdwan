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


def model(sot):
    """Expand sot.yml into one dict per site: tunnels, SLA peers, SD-WAN rules, route policy."""
    hub, branches, trans = sot["hub"], sot["branches"], sot["transports"]
    h = dict(hub, tunnels=[], peers=[], rules=[])
    sites, links = [h], []
    nets = lambda x: [x["corp"]["lan"], x["voice"]["lan"], x["loopback"] + "/32"]   # guest is never advertised
    corp = [*nets(hub), *hub["ospf_prefixes"]]
    lans = [n for b in branches for n in nets(b)]
    h["prefix_lists"] = {f"FROM-{b['name'].upper()}": nets(b) for b in branches}
    h["prefix_lists"].update({"TO-BRANCHES": corp + lans, "BGP-TO-OSPF": lans, "DC-PREFIXES": hub["ospf_prefixes"]})
    nid = 0
    for i, b in enumerate(branches):
        s = dict(b, tunnels=[], rules=[])
        others = [n for x in branches if x is not b for n in nets(x)]
        s["prefix_lists"] = {"FROM-HUB": corp + others, "TO-HUB": nets(b)}
        hub_ids, br_ids = {}, {}
        for k, t in enumerate(trans, 1):
            a, z = list(list(ipaddress.ip_network(t["overlay"]).subnets(new_prefix=30))[i].hosts())
            nid += 1
            hub_ids[t["name"]], br_ids[t["name"]] = nid, k
            psk = f"__PSK_{t['name']}_{b['name']}__".upper()
            hn, bn = f"{t['name']}-{b['name']}", f"{t['name']}-hub"
            h["tunnels"].append(dict(id=nid, name=hn, port=t["port"], remote_gw=b["underlay"][t["name"]], local_ip=a, peer_ip=z,
                                     peer_asn=b["asn"], psk=psk, map_in=f"FROM-{b['name'].upper()}", map_out="TO-BRANCHES"))
            s["tunnels"].append(dict(id=k, name=bn, port=t["port"], remote_gw=hub["underlay"][t["name"]], local_ip=z, peer_ip=a,
                                     peer_asn=hub["asn"], psk=psk, map_in="FROM-HUB", map_out="TO-HUB"))
            links.append(dict(branch=b["name"], transport=t["name"], net=f"{ipaddress.ip_address(int(a) - 1)}/30", hub_ip=a, branch_ip=z))
        h["peers"].append(dict(name=b["name"], loopback=b["loopback"], members=list(hub_ids.values())))
        s["peers"] = [dict(name="hub", loopback=hub["loopback"], members=list(br_ids.values()))]
        for app in sot["apps"]:
            tos = app.get("dscp_tos")
            h["rules"].append(dict(name=f"{app['name']}-{b['name']}", tos=tos, dst=[f"site-{b['name']}"], peer=b["name"],
                                   members=[hub_ids[x] for x in app["prefer"]]))
            s["rules"].append(dict(name=app["name"], tos=tos, dst=["site-hub"] + [f"site-{x['name']}" for x in branches if x is not b],
                                   peer="hub", members=[br_ids[x] for x in app["prefer"]]))
        sites.append(s)
    return sites, links


def lld(sot, sites, links):
    o = ["# Low-level design (generated)", "", "Generated from `sot.yml` by `render.py`. Change the source file, not this page.", "", "## Sites", "",
         "| Site | ASN | Router ID | Corp VLAN | Voice VLAN | Guest uplink | " + " | ".join(f"{t['name']} ({t['port']})" for t in sot["transports"]) + " |", "|---|---|---|---|---|---|" + "---|" * len(sot["transports"])]
    o += [f"| {s['name']} | {s['asn']} | {s['loopback']} | {s['corp']['lan']} | {s['voice']['lan']} | {s.get('guest_uplink', '-')} | " + " | ".join(s["underlay"][t["name"]] for t in sot["transports"]) + " |" for s in sites]
    o += ["", "## Segments", "", "| Segment | VLAN | VRF | Reaches |", "|---|---|---|---|"]
    o += [f"| {k} | {v['vlan']} | {v['vrf']} | {'Internet only, through its own uplink with NAT' if v['vrf'] else 'All sites, data center, internet with NAT'} |" for k, v in sot["segments"].items()]
    o += ["", "## Overlay tunnels", "", "| Branch | Transport | Subnet | Hub IP | Branch IP |", "|---|---|---|---|---|"]
    o += [f"| {l['branch']} | {l['transport']} | {l['net']} | {l['hub_ip']} | {l['branch_ip']} |" for l in links]
    o += ["", "## SD-WAN rules", "", "| Site | Rule | Match ToS | SLA probe | Tunnel order |", "|---|---|---|---|---|"]
    for s in sites:
        nm = {t["id"]: t["name"] for t in s["tunnels"]}
        o += [f"| {s['name']} | {r['name']} | {r['tos'] or 'any'} | sla-{r['peer']} | {' → '.join(nm[m] for m in r['members'])} |" for r in s["rules"]]
    o += ["", "## Route policy", "", "| Site | Prefix list / route map | Permits |", "|---|---|---|"]
    for s in sites:
        o += [f"| {s['name']} | {k} | {', '.join(v)} |" for k, v in s["prefix_lists"].items()]
    return "\n".join(o) + "\n"


def outputs():
    sot = yaml.safe_load((ROOT / "sot.yml").read_text())
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(ROOT / "templates"), trim_blocks=True, undefined=jinja2.StrictUndefined, keep_trailing_newline=True)
    env.filters.update(dotted=dotted, mask=lambda p: str(ipaddress.ip_network(p).netmask), host=lambda p, n: str(ipaddress.ip_network(p)[n]))
    sites, links = model(sot)
    tpl = env.get_template("fortigate.conf.j2")
    out = {f"build/{s['name']}.conf": tpl.render(**sot, s=s, all_sites=sites) for s in sites}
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
