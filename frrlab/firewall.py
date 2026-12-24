#!/usr/bin/env python3
"""Turn the firewall policies of a rendered FortiGate config into iptables rules, so the lab enforces the same policy.
    firewall.py build/br1.conf inside=lan.10,lan.20 overlay=inet-hub,mpls-hub ... | iptables-restore --noflush
Policies are read top to bottom, first match wins, and replies follow the session, as on a FortiGate. Traffic to the
firewall itself (lo0: probes, SNMP) is left out. It tests the policy, not the FortiGate's firewall engine."""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from simulate import Device

SERVICES = {"ALL": [""], "HTTP": ["-p tcp --dport 80"], "HTTPS": ["-p tcp --dport 443"], "DNS": ["-p udp --dport 53", "-p tcp --dport 53"],
            "PING": ["-p icmp --icmp-type echo-request"], "SNMP": ["-p udp --dport 161"]}


def rules(conf, zones):
    d = Device("fw", conf); out = ["-A FORWARD -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT"]
    def nets(names):
        flat = [m for n in names for m in d.group.get(n, [n])]
        return [""] if "all" in flat else [str(d.addr[n]) for n in flat]
    for i, p in d.c["firewall policy"].items():
        src, dst = p["srcintf"][0], p["dstintf"][0]
        if dst == "lo0":
            continue
        target = "ACCEPT" if p.get("action", ["deny"])[0] == "accept" else "DROP"
        for a in ([""] if src == "any" else zones[src]):
            for b in ([""] if dst == "any" else zones[dst]):
                for s in nets(p["srcaddr"]):
                    for t in nets(p["dstaddr"]):
                        for svc in (x for name in p["service"] for x in SERVICES[name]):
                            parts = ["-A FORWARD", a and f"-i {a}", b and f"-o {b}", s and f"-s {s}", t and f"-d {t}", svc, f'-m comment --comment "policy {i} {p["name"][0]}"', f"-j {target}"]
                            out.append(" ".join(x for x in parts if x))
    return out


if __name__ == "__main__":
    zones = {k: v.split(",") for k, v in (a.split("=") for a in sys.argv[2:])}
    print("\n".join(["*filter", ":FORWARD DROP [0:0]", *rules(pathlib.Path(sys.argv[1]).read_text(), zones), "COMMIT"]))
