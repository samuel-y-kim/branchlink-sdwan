#!/usr/bin/env python3
"""A small SD-WAN decision loop for the lab: probe each tunnel, then point each traffic class at the first tunnel that meets the SLA.
    steer.py <destination prefix> <transport>=<tunnel>=<peer ip> ...
Targets and preferences come from sot.yml, the same numbers the FortiGate configs use. It stands in for FortiGate SD-WAN; it is not it."""
import collections, json, os, pathlib, re, subprocess, sys, threading, time
import yaml

sot = yaml.safe_load((pathlib.Path(__file__).resolve().parents[1] / "sot.yml").read_text())
SLA, dst = sot["sla"], sys.argv[1]
LINKS = {t: (dev, peer) for t, dev, peer in (a.split("=") for a in sys.argv[2:])}
STATE = os.environ.get("STEER_STATE")
TABLE = {"voice": "46", "business": "main"}


class Probe:
    def __init__(self, peer):
        self.last = collections.deque(maxlen=20); self.rtt = collections.deque(maxlen=20); self.good = SLA["recover_after"]; self.ok = self.alive = True; self.loss = self.latency = 0.0
        threading.Thread(target=self.run, args=(peer,), daemon=True).start()

    def run(self, peer):
        p = subprocess.Popen(["ping", "-n", "-O", "-i", str(SLA["probe_ms"] / 1000), "-W", "1", peer], stdout=subprocess.PIPE, text=True)
        for line in p.stdout:
            m = re.search(r"time=([\d.]+)", line)
            if m or "no answer" in line:
                self.add(float(m.group(1)) if m else None)

    def add(self, rtt):
        self.last.append(rtt is not None); self.good = self.good + 1 if rtt is not None else 0
        if rtt is not None: self.rtt.append(rtt)
        self.alive = any(list(self.last)[-SLA["fail_after"]:])
        loss = 100 * (1 - sum(self.last) / len(self.last)); r = list(self.rtt)
        jitter = sum(abs(a - b) for a, b in zip(r, r[1:])) / max(1, len(r) - 1)
        self.loss, self.latency = round(loss, 1), round(sum(r) / len(r), 2) if r else 0.0
        within = loss <= SLA["loss_pct"] and (not r or sum(r) / len(r) <= SLA["latency_ms"]) and jitter <= SLA["jitter_ms"]
        if not within: self.ok = False
        elif self.good >= SLA["recover_after"]: self.ok = True


probes, now = {t: Probe(peer) for t, (_, peer) in LINKS.items()}, {}
while True:
    for app in sot["apps"]:
        order = app["prefer"]
        pick = next((t for t in order if probes[t].ok and probes[t].alive), None) or next((t for t in order if probes[t].alive), None) or now.get(app["name"], order[0])
        if now.get(app["name"]) != pick:
            subprocess.run(["ip", "route", "replace", dst, "dev", LINKS[pick][0], "table", TABLE[app["name"]]], check=True)
            print(f"{time.time():.1f} {app['name']} -> {pick}", flush=True); now[app["name"]] = pick
    if STATE:   # for exporter.py; replaced in one step, so a reader never sees half a file
        tmp = pathlib.Path(STATE + ".tmp"); tmp.write_text(json.dumps({t: dict(alive=p.alive, loss=p.loss, latency=p.latency) for t, p in probes.items()})); tmp.replace(STATE)
    time.sleep(0.1)
