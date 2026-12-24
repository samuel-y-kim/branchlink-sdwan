#!/usr/bin/env python3
"""Failure simulator. Reads the rendered FortiGate configs (not sot.yml), works out BGP, OSPF, SD-WAN and policy
decisions, then fails every combination of parts and checks where traffic goes.
    python3 simulate.py            write docs/simulation.md
    python3 simulate.py --check    fail on any broken expectation or a stale report (CI)
It is a model of documented FortiOS behavior, in its settled state. It does not measure time and is not a device test."""
import ipaddress as ip, itertools, pathlib, shlex, sys

ROOT = pathlib.Path(__file__).resolve().parent
net = lambda a, m: ip.ip_network(f"{a}/{m}", strict=False)


def parse(text):
    """FortiOS text -> nested dicts. 'config'/'edit' become keys, 'set' becomes a list of values."""
    root = {}; stack = [root]
    for line in text.splitlines():
        w = shlex.split(line, comments=False) if line.strip() and not line.startswith("#") else []
        if not w:
            continue
        if w[0] in ("config", "edit"):
            stack.append(stack[-1].setdefault(" ".join(w[1:]), {}))
        elif w[0] in ("end", "next"):
            stack.pop()
        elif w[0] == "set":
            stack[-1][w[1]] = w[2:]
    return root


class Device:
    def __init__(self, name, text):
        c = self.c = parse(text); self.name = name
        self.ifs = c["system interface"]; self.bgp = c["router bgp"]; self.asn = int(self.bgp["as"][0])
        self.is_hub = "router ospf" in c
        self.p1 = c["vpn ipsec phase1-interface"]
        self.zone = {i: z for z, d in c["system zone"].items() for i in d["interface"]}
        self.members = {}
        for i, m in c["system sdwan"]["members"].items():
            self.members[i] = m["interface"][0]; self.zone[m["interface"][0]] = m["zone"][0]
        self.addr = {n: net(*a["subnet"]) if len(a["subnet"]) == 2 else ip.ip_network(a["subnet"][0]) for n, a in c["firewall address"].items()}
        self.group = {n: g["member"] for n, g in c["firewall addrgrp"].items()}
        self.maps = {}
        lists = {n: [net(*r["prefix"]) for r in p["rule"].values()] for n, p in c["router prefix-list"].items()}
        for n, m in c["router route-map"].items():
            self.maps[n] = [(r.get("action", ["permit"])[0], lists.get(r.get("match-ip-address", [None])[0]), r.get("match-tag", [None])[0], r.get("set-tag", [None])[0]) for r in m["rule"].values()]

    def ip_of(self, i): return self.ifs[i]["ip"][0]
    def vrf(self, i): return self.ifs[i].get("vrf", ["0"])[0]

    def permit(self, name, prefix, tag=None):
        """-> (allowed, tag). A route map ends in an implicit deny."""
        for action, plist, mtag, stag in self.maps[name]:
            if (plist is None or prefix in plist) and (mtag is None or mtag == tag):
                return action == "permit", stag or tag
        return False, tag

    def matches(self, names, addr):
        flat = [m for n in names for m in self.group.get(n, [n])]
        return any(n == "all" or addr in self.addr[n] for n in flat)

    def allowed(self, src_if, dst_if, src, dst, service):
        a, b = self.zone.get(src_if, src_if), self.zone.get(dst_if, dst_if)
        for p in self.c["firewall policy"].values():
            if p["srcintf"][0] in (a, "any") and p["dstintf"][0] in (b, "any") and self.matches(p["srcaddr"], src) and self.matches(p["dstaddr"], dst) \
                    and ("ALL" in p["service"] or service in p["service"]):
                return p.get("action", ["deny"])[0] == "accept"
        return False


class Network:
    """The settled network with a set of failed parts, such as {'hub', 'br1:port1'}. 'hub:port2' is a hub's LAN."""
    def __init__(self, devs, dc_prefixes, failed=frozenset()):
        self.devs = {n: d for n, d in devs.items() if n not in failed}
        self.failed, self.dc = failed, dc_prefixes
        up = lambda d, port: f"{d.name}:{port}" not in failed
        self.up = up
        owner = {(d.ip_of(p), p): d for d in self.devs.values() for p in ("port1", "port3")}
        self.peer = {}   # (device, tunnel) -> (device, tunnel)
        for d in self.devs.values():
            for t, cfg in d.p1.items():
                port = cfg["interface"][0]; far = owner.get((cfg["remote-gw"][0], port))
                if not far or not up(d, port) or not up(far, port):
                    continue
                for ft, fc in far.p1.items():
                    if fc["remote-gw"][0] == d.ip_of(port) and fc["interface"][0] == port and fc["psksecret"] == cfg["psksecret"] and fc["proposal"] == cfg["proposal"] \
                            and far.ip_of(ft) == d.ifs[t]["remote-ip"][0]:
                        self.peer[d.name, t] = (far.name, ft)
        self.converge()

    def lan_up(self, d): return self.up(d, "port2")

    def connected(self, d):
        out = {}
        for i, c in d.ifs.items():
            if "ip" not in c or i in d.p1 or d.vrf(i) != "0":
                continue
            port = c.get("interface", [i])[0]
            if port.startswith("port") and not self.up(d, port):
                continue
            out[net(*c["ip"])] = i
        return out

    def converge(self):
        rib = {n: {} for n in self.devs}      # device -> prefix -> {tunnel: as_path}
        ospf = {n: {} for n in self.devs}     # hubs: prefix -> (next hop, tag)
        core = {}
        for _ in range(12):
            before = repr((rib, ospf, core))
            best = {n: {p: min(paths.values(), key=len) for p, paths in r.items() if paths} for n, r in rib.items()}
            adv = {}
            for d in self.devs.values():
                conn = self.connected(d)
                a = {net(*x["prefix"]): () for x in d.bgp["network"].values() if net(*x["prefix"]) in conn}
                if d.is_hub:
                    a.update({p: () for p, (_, tag) in ospf[d.name].items() if p not in best[d.name] and d.permit("OSPF-TO-BGP", p, tag)[0]})
                a.update({p: path for p, path in best[d.name].items() if p not in a})
                adv[d.name] = a
            new = {n: {} for n in self.devs}
            for (n, t), (fn, ft) in self.peer.items():
                d, far = self.devs[n], self.devs[fn]
                mine, theirs = d.bgp["neighbor"].get(d.ifs[t]["remote-ip"][0]), far.bgp["neighbor"].get(d.ip_of(t))
                if not mine or not theirs or int(mine["remote-as"][0]) != far.asn or int(theirs["remote-as"][0]) != d.asn:
                    continue
                for p, path in adv[fn].items():
                    path = (far.asn, *path)
                    if d.asn not in path and far.permit(theirs["route-map-out"][0], p)[0] and d.permit(mine["route-map-in"][0], p)[0]:
                        new[n].setdefault(p, {})[t] = path
            for n, r in new.items():          # ebgp-multipath: keep every path as short as the best one, else only one
                multi = self.devs[n].bgp.get("ebgp-multipath") == ["enable"]
                for p, paths in r.items():
                    k = min(map(len, paths.values())); keep = {t: x for t, x in sorted(paths.items()) if len(x) == k}
                    r[p] = keep if multi else dict(list(keep.items())[:1])
            hubs = [d for d in self.devs.values() if d.is_hub and self.lan_up(d)]
            ext = {}
            for d in hubs:
                metric = int(d.c["router ospf"]["redistribute bgp"]["metric"][0])
                for p in new[d.name]:
                    ok, tag = d.permit("BGP-TO-OSPF", p)
                    if ok:
                        ext.setdefault(p, []).append((metric, d.name, tag))
            core = {p: min(v) for p, v in ext.items()}
            ospf = {n: {} for n in self.devs}
            for d in hubs:
                ospf[d.name] = {p: ("core", None) for p in self.dc}
                ospf[d.name].update({p: (h, tag) for p, (m, h, tag) in core.items() if h != d.name})
            rib = new
            if repr((rib, ospf, core)) == before:
                break
        else:
            raise RuntimeError(f"routing does not settle with {sorted(self.failed)}")
        self.rib, self.ospf, self.core = rib, ospf, core

    def lookup(self, d, dst, vrf="0"):
        """Longest match, then distance: connected, eBGP, OSPF, blackhole, default. -> (kind, next)"""
        if vrf != "0":
            for r in d.c["router static"].values():
                if "device" in r and d.vrf(r["device"][0]) == vrf:
                    return "internet", r["device"][0]
            return "drop", None
        c = [(p.prefixlen, 3, "connected", i) for p, i in self.connected(d).items() if dst in p]
        c += [(p.prefixlen, 2, "bgp", sorted(t)) for p, t in self.rib[d.name].items() if dst in p]
        c += [(p.prefixlen, 1, "ospf", h) for p, (h, _) in self.ospf[d.name].items() if dst in p]
        for r in d.c["router static"].values():
            if "blackhole" in r and dst in net(*r["dst"]):
                c.append((net(*r["dst"]).prefixlen, 0, "blackhole", None))
            elif "dst" not in r and d.vrf(r["device"][0]) == "0" and self.up(d, r["device"][0]):
                c.append((0, 0, "internet", r["device"][0]))
        return max(c, key=lambda x: x[:2])[2:] if c else ("drop", None)

    def egress(self, d, dst, tos):
        kind, via = self.lookup(d, dst)
        if kind == "bgp":
            for r in d.c["system sdwan"]["service"].values():
                if ("tos" not in r or r["tos"][0] == tos) and d.matches(r["dst"], dst):
                    for m in r["priority-members"]:
                        if d.members[m] in via:
                            return kind, d.members[m]
            return kind, via[0]
        return kind, via

    def trace(self, start, src_if, src, dst, tos="0x00", service="ALL"):
        """-> (result, devices crossed). result: delivered, internet, dropped..."""
        n, i, src, dst, path = start, src_if, ip.ip_address(src), ip.ip_address(dst), []
        for _ in range(8):
            if n == "core":
                path.append("core")
                hit = [v for p, v in self.core.items() if dst in p]
                if any(dst in p for p in self.dc):
                    return "delivered", path
                if not hit:
                    return "dropped: no route at core", path
                n, i = hit[0][1], "corp"; continue
            if n not in self.devs:
                return "dropped: device down", path
            d = self.devs[n]; path.append(n)
            kind, via = (self.lookup(d, dst, d.vrf(i)) if d.vrf(i) != "0" else self.egress(d, dst, tos))
            if kind in ("blackhole", "drop"):
                return f"dropped: {kind}", path
            out = via if kind in ("connected", "bgp", "internet") else "corp"
            if out != i and not d.allowed(i, out, src, dst, service):
                return "dropped: policy", path
            if kind == "internet":
                return "internet", path
            if kind == "connected":
                return "delivered", path
            if kind == "bgp":
                n, i = self.peer[n, out]
            else:
                n, i = via, "corp"
        return "dropped: loop", path


def load(edit=lambda name, text: text, confs=None):
    """edit() lets the tests plant a fault in a config before it is read. confs replaces the files in build/."""
    confs = confs or {f.stem: f.read_text() for f in sorted((ROOT / "build").glob("*.conf"))}
    devs = {n: Device(n, edit(n, t)) for n, t in confs.items()}
    hub = next(d for d in devs.values() if d.is_hub)
    return devs, [p for p in [net(*r["prefix"]) for r in hub.c["router prefix-list"]["DC-PREFIXES"]["rule"].values()]]


HOST = {"br1": "10.50.21.10", "br2": "10.50.22.10"}; VOICE = {"br1": "10.50.121.10", "br2": "10.50.122.10"}; DC = "172.16.10.1"


def physically_possible(net_, a, b):
    """Independent of routing: is there a hub with working tunnels (and LAN, for the data center)?"""
    hubs = [d for d in net_.devs.values() if d.is_hub]   # from ports alone, so a wrong key or address counts as a fault
    t = {(x.name, h.name) for h in hubs for x in net_.devs.values() for p in ("port1", "port3") if net_.up(x, p) and net_.up(h, p)}
    if b == "dc":
        return any((a, h.name) in t and net_.lan_up(h) for h in hubs)
    return any((a, h.name) in t and (b, h.name) in t for h in hubs)


def examine(net_):
    """-> list of broken expectations for one failure state."""
    bad, dead = [], net_.devs
    flows = [(a, i, h[a], "dc", DC, tos) for a in HOST for i, h, tos in (("corp", HOST, "0x00"), ("voice", VOICE, "0xb8"))]
    flows += [(a, "corp", HOST[a], b, HOST[b], "0x00") for a, b in (("br1", "br2"), ("br2", "br1"))]
    for a, i, src, b, dst, tos in flows:
        if not net_.up(dead[a], "port2") or (b in dead and not net_.lan_up(dead[b])):
            continue
        res, path = net_.trace(a, i, src, dst, tos)
        want = physically_possible(net_, a, b)
        if (res == "delivered") != want:
            bad.append(f"{a} {i} to {b}: {res}, expected {'delivered' if want else 'dropped'}")
        if net_.trace(a, i, src, dst, tos, "HTTP")[0] == "internet":   # web is what local breakout lets out
            bad.append(f"{a} {i} to {b}: company traffic reached the internet")
        if res == "delivered":
            back, rpath = net_.trace("core" if b == "dc" else b, "corp", dst, src, tos)
            if back != "delivered" or [x for x in path if x.startswith("hub")] != [x for x in rpath if x.startswith("hub")][::-1]:
                bad.append(f"{a} {i} to {b}: goes {path}, returns {back} {rpath}")
    for a in HOST:
        for dst in (DC, HOST["br1"], HOST["br2"], "10.255.0.1"):
            if any(net_.trace(a, "guest", "192.168.30.50", dst, service=x)[0] == "delivered" for x in ("ALL", "HTTP")):
                bad.append(f"guest at {a} reached {dst}")
    return bad


def run(depth=3, edit=lambda name, text: text):
    devs, dc = load(edit)
    hubs = [n for n, d in devs.items() if d.is_hub]; brs = [n for n in devs if n not in hubs]
    parts = hubs + [f"{h}:{p}" for h in hubs for p in ("port1", "port3", "port2")] + [f"{b}:{p}" for b in brs for p in ("port1", "port3")]
    rows, broken = [], []
    for k in range(depth + 1):
        n = ok = 0
        for f in itertools.combinations(parts, k):
            s = Network(devs, dc, frozenset(f)); n += 1
            for b in examine(s):
                broken.append((f, b))
            ok += all(s.trace(b, "corp", HOST[b], DC)[0] == "delivered" for b in brs)
        rows.append((k, n, ok))
    return devs, dc, rows, broken


LABEL = {"hub": "Hub 1 off", "hub2": "Hub 2 off", "hub:port2": "Hub 1 loses the data center LAN", "hub:port1": "Hub 1 loses internet", "hub:port3": "Hub 1 loses MPLS", "br1:port1": "Branch 1 loses internet", "br1:port3": "Branch 1 loses MPLS"}


def report():
    devs, dc, rows, broken = run()
    o = ["# Failure simulation (generated)", "", "Written by `simulate.py` from the rendered FortiGate configs. **This is a model, not a device test:** it shows where traffic", "goes after the network settles, and says nothing about how long that takes.", "",
         "## Every combination of failures", "", "Parts that can fail: each hub, each hub's internet, MPLS and LAN port, and each branch's internet and MPLS link (12 parts).", "",
         "| Parts failed together | Combinations | Both branches still reach the data center |", "|---|---|---|"]
    o += [f"| {k} | {n} | {ok} ({round(ok * 100 / n)}%) |" for k, n, ok in rows]
    o += ["", f"Broken expectations: **{len(broken)}**. Checked in every combination: traffic arrives whenever a working path exists, both directions", "cross the same hub, guests never reach a company address, and company traffic never leaves through the internet.", "",
          "Known limit: a working path means both ends reach the same hub. If branch 1 can only reach hub 1 and branch 2 only hub 2,", "they cannot talk to each other, although both still reach the data center. That takes four failures at once.", "",
          "## Where branch 1 traffic goes", "", "| Failure | Business apps | Voice |", "|---|---|---|"]
    for f in [(), ("br1:port1",), ("br1:port3",), ("hub",), ("hub2",), ("hub:port1",), ("hub:port3",), ("hub:port2",), ("hub", "br1:port1"), ("br1:port1", "br1:port3")]:
        s = Network(devs, dc, frozenset(f)); cell = []
        for i, src, tos in (("corp", HOST["br1"], "0x00"), ("voice", VOICE["br1"], "0xb8")):
            res, _ = s.trace("br1", i, src, DC, tos)
            cell.append(s.egress(s.devs["br1"], ip.ip_address(DC), tos)[1].replace("-hub2", " to hub 2").replace("-hub", " to hub 1").replace("mpls", "MPLS").replace("inet", "Internet") if res == "delivered" else res.capitalize())
        o.append(f"| {' + '.join(LABEL[x] for x in f) or 'None'} | {cell[0]} | {cell[1]} |")
    return "\n".join(o) + "\n", broken


if __name__ == "__main__":
    text, broken = report(); f = ROOT / "docs/simulation.md"
    for x in broken[:15]:
        print("BROKEN", *x)
    if "--check" in sys.argv:
        stale = not f.exists() or f.read_text() != text
        print(f"{len(broken)} broken expectations" + (", report is stale" if stale else "")); sys.exit(bool(broken or stale))
    f.write_text(text); print(text)
