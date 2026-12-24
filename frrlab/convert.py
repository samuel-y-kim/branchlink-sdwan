#!/usr/bin/env python3
"""FortiGate config -> FRR config, so the routing policy can run on real BGP and OSPF without a license.
    convert.py <output dir>     writes <device>.conf and <device>.addr for every config in build/, plus the core router
Only routing is converted. IPsec, SD-WAN rules, firewall policy, NAT and QoS need a FortiGate."""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import simulate
from simulate import net


def frr(d):
    c, o = d.c, ["frr defaults traditional", f"hostname {d.name}", "no ipv6 forwarding"]
    for r in c["router static"].values():
        if "blackhole" in r:
            o.append(f"ip route {net(*r['dst'])} blackhole {r['distance'][0]}")
        elif d.vrf(r["device"][0]) == "0":
            o.append(f"ip route 0.0.0.0/0 {r['gateway'][0]}")
    for n, p in c["router prefix-list"].items():
        o += [f"ip prefix-list {n} seq {int(i) * 5} permit {net(*r['prefix'])}" for i, r in p["rule"].items()]
    for n, m in c["router route-map"].items():
        for i, r in m["rule"].items():
            o.append(f"route-map {n} {r.get('action', ['permit'])[0]} {int(i) * 10}")
            if "match-ip-address" in r: o.append(f" match ip address prefix-list {r['match-ip-address'][0]}")
            if "match-tag" in r: o.append(f" match tag {r['match-tag'][0]}")
            if "set-tag" in r: o.append(f" set tag {r['set-tag'][0]}")
            o.append("exit")
    b = d.bgp
    o += [f"router bgp {d.asn}", f" bgp router-id {b['router-id'][0]}", " bgp network import-check", f" timers bgp {b['keepalive-timer'][0]} {b['holdtime-timer'][0]}"]
    for ip_, n in b["neighbor"].items():
        o += [f" neighbor {ip_} remote-as {n['remote-as'][0]}", f" neighbor {ip_} description {n['description'][0]}", f" neighbor {ip_} timers connect 5"]
    o.append(" address-family ipv4 unicast")
    o.append(f"  maximum-paths {8 if b.get('ebgp-multipath') == ['enable'] else 1}")
    o += [f"  network {net(*x['prefix'])}" for x in b["network"].values()]
    if "redistribute ospf" in b:
        o.append(f"  redistribute ospf route-map {b['redistribute ospf']['route-map'][0]}")
    for ip_, n in b["neighbor"].items():
        o += [f"  neighbor {ip_} soft-reconfiguration inbound", f"  neighbor {ip_} maximum-prefix {n['maximum-prefix'][0]}",
              f"  neighbor {ip_} route-map {n['route-map-in'][0]} in", f"  neighbor {ip_} route-map {n['route-map-out'][0]} out"]
    o += [" exit-address-family", "exit"]
    if d.is_hub:
        s = c["router ospf"]; r = s["redistribute bgp"]
        for i in s["ospf-interface"].values():
            o += [f"interface {i['interface'][0]}", f" ip ospf hello-interval {i['hello-interval'][0]}", f" ip ospf dead-interval {i['dead-interval'][0]}", "exit"]
        o += ["router ospf", f" ospf router-id {s['router-id'][0]}", *[f" network {net(*x['prefix'])} area {x['area'][0]}" for x in s["network"].values()],
              f" redistribute bgp metric {r['metric'][0]} route-map {r['routemap'][0]}", "exit"]
    return "\n".join(o) + "\n"


def addresses(d):
    """interface kind address [peer]. kind: tunnel, lan (shared or host segment), or dummy."""
    out = []
    for i, c in d.ifs.items():
        if "ip" not in c or d.vrf(i) != "0":
            continue
        if i in d.p1:
            far = next(n for n, x in DEVS.items() if any(x.ip_of(t) == c["remote-ip"][0] for t in x.p1))
            out.append(f"{i} tunnel {c['ip'][0]}/30 {far}")
        else:
            plen = net(*c["ip"]).prefixlen
            out.append(f"{i} {'lan' if i == 'corp' else 'dummy'} {c['ip'][0]}/{plen}")
    return "\n".join(out) + "\n"


def core(hub):
    i = next(iter(hub.c["router ospf"]["ospf-interface"].values()))
    corp = net(*hub.ifs["corp"]["ip"])
    return "\n".join(["frr defaults traditional", "hostname core", "interface corp", f" ip ospf hello-interval {i['hello-interval'][0]}", f" ip ospf dead-interval {i['dead-interval'][0]}", "exit",
                      "router ospf", f" ospf router-id {corp[1]}", *[f" network {p} area 0.0.0.0" for p in (corp, *DC)], "exit"]) + "\n"


DEVS, DC = simulate.load()

if __name__ == "__main__":
    out = pathlib.Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    for n, d in DEVS.items():
        (out / f"{n}.conf").write_text(frr(d)); (out / f"{n}.addr").write_text(addresses(d))
    (out / "core.conf").write_text(core(DEVS["hub"]))
