#!/usr/bin/env python3
"""Capacity plan for the sample customer. Writes docs/customer/03-capacity-plan.md   (--check: fail if stale or over a limit)
Demand is an assumption from the sample discovery. Shaper, addressing and BGP limits come from sot.yml."""
import math, pathlib, sys
import yaml, render

ROOT = pathlib.Path(__file__).resolve().parent
SITES = {"br1": 60, "br2": 40}                 # users
CALLS, APP_KBPS, GROWTH, TARGET = 0.20, 300, 1.30, 0.70   # calls per user at peak, kbps per user, 3-year growth, max planned link load
LINK = {"inet": 100, "mpls": 50}               # Mbps per branch, from the sample discovery


def esp(ip_bytes):
    """Bytes on the wire for one packet in an AES-256-CBC / SHA-256 tunnel: outer IP, ESP, IV, padding, checksum."""
    return 20 + 8 + 16 + math.ceil((ip_bytes + 2) / 16) * 16 + 16


def plan():
    sot = yaml.safe_load((ROOT / "sot.yml").read_text()); rows, bad = [], []
    voice_clear, voice_wire = 200 * 50 * 8 / 1000, esp(200) * 50 * 8 / 1000      # G.711, 20 ms: 50 packets/s of 200 bytes
    app_factor = esp(1300) / 1300
    guaranteed = {a["name"]: a["shaper"]["guaranteed_kbps"] for a in sot["apps"]}
    for s, users in SITES.items():
        calls = math.ceil(users * CALLS * GROWTH); v = calls * voice_wire / 1000; b = users * APP_KBPS * GROWTH * app_factor / 1000
        worst = {k: (v + b) / m for k, m in LINK.items()}
        rows.append((s, users, calls, v, b, worst))
        if calls * voice_clear > guaranteed["voice"]: bad.append(f"{s}: voice needs more than its guaranteed {guaranteed['voice']} kbps")
        bad += [f"{s}: {k} alone would run at {x:.0%}" for k, x in worst.items() if x > TARGET]
    per, base = 3, 3 + len(sot["dc"]["prefixes"]); n = render.MAX_BRANCHES
    lim = sot["bgp"]["max_prefix"]
    if base + per * n > lim["from_hub"]: bad.append(f"BGP limit from hub {lim['from_hub']} is below the {base + per * n} prefixes of {n} branches")
    if per > lim["from_branch"]: bad.append("BGP limit from branch is too low")
    o = ["# Capacity plan (generated, sample customer)", "", "> Fictional customer. Demand figures are assumptions, not measurements. Written by `capacity.py`.", "", "## Assumptions", "",
         f"- {CALLS:.0%} of users on a call at peak, G.711 at {voice_clear:.0f} kbps, {voice_wire:.0f} kbps inside IPsec", f"- {APP_KBPS} kbps of business traffic per user at the busy hour, {app_factor - 1:.0%} IPsec overhead on 1,300-byte packets",
         f"- {GROWTH - 1:.0%} growth over three years; a link is planned to at most {TARGET:.0%}", f"- Each branch has {LINK['inet']} Mbps internet and {LINK['mpls']} Mbps MPLS", "", "## Branch links, after growth", "",
         "Failover sizing: each link must carry the whole branch alone.", "", "| Branch | Users today | Calls | Voice | Business | Total | Internet alone | MPLS alone |", "|---|---|---|---|---|---|---|---|"]
    o += [f"| {s} | {u} | {c} | {v:.1f} Mbps | {b:.1f} Mbps | {v + b:.1f} Mbps | {w['inet']:.0%} | {w['mpls']:.0%} |" for s, u, c, v, b, w in rows]
    t = sum(v + b for *_, v, b, _ in rows)
    o += ["", f"Voice is guaranteed {guaranteed['voice']} kbps before encryption, enough for {int(guaranteed['voice'] // voice_clear)} calls at once per branch.", "", "## Hubs", "",
          f"One hub must carry everything if the other fails: **{t:.0f} Mbps** of IPsec traffic, each way at peak. Check it against the vendor's IPsec figure for the exact model and", "license, with the security features that will be on. A lab VM with one CPU is not sized for this.", "", "## Growth limits in the design", "", "| Limit | Value | Set by |", "|---|---|---|",
          f"| Branches | {n} | Tunnel addressing: 64 /30s per transport, split over two hubs |", f"| Prefixes a branch learns at {n} branches | {base + per * (n - 1)}, limit {lim['from_hub']} | `max_prefix.from_hub` |",
          f"| Prefixes a hub accepts per branch | {per}, limit {lim['from_branch']} | `max_prefix.from_branch` |", f"| Tunnels per hub at {n} branches | {n * len(sot['transports'])} | Check against the hub model |", "",
          "Finding: the first version used one BGP prefix limit of 20 everywhere. From the seventh branch on, every branch would have learned more than", "20 prefixes, and the sessions would have shut down. The limits are now separate and sized for 32 branches."]
    return "\n".join(o) + "\n", bad


if __name__ == "__main__":
    text, bad = plan(); f = ROOT / "docs/customer/03-capacity-plan.md"
    for b in bad: print("OVER LIMIT:", b)
    if "--check" in sys.argv:
        stale = not f.exists() or f.read_text() != text; print("capacity plan " + ("is stale" if stale else "is current")); sys.exit(bool(bad or stale))
    f.write_text(text); print(text); sys.exit(bool(bad))
