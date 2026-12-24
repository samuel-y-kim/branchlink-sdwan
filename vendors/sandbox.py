#!/usr/bin/env python3
"""Read a Cisco SD-WAN Manager: devices, site IDs, OMP peers and BFD sessions. Sends no configuration.

    python3 vendors/sandbox.py https://MANAGER --user NAME --insecure      # asks for the password

--insecure accepts the self-signed certificate that lab managers use. The result goes to evidence/cisco-sandbox.json.
"""
import argparse, collections, getpass, http.cookiejar, json, pathlib, ssl, sys
import urllib.error, urllib.parse, urllib.request

KEEP = ("host-name", "system-ip", "site-id", "device-type", "device-model", "version", "reachability")


class Manager:
    def __init__(self, url, user, password, insecure=False):
        self.url = url.rstrip("/")
        ctx = ssl._create_unverified_context() if insecure else ssl.create_default_context()
        self.http = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx),
                                                urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        form = urllib.parse.urlencode({"j_username": user, "j_password": password}).encode()
        # a failed login answers 200 with the HTML login page
        if b"<html" in self.http.open(self.url + "/j_security_check", form, timeout=30).read().lower():
            raise PermissionError("login refused")

    def get(self, path, **query):
        q = "?" + urllib.parse.urlencode(query) if query else ""
        with self.http.open(f"{self.url}/dataservice/{path}{q}", timeout=60) as r:
            return json.load(r).get("data", [])


def collect(m):
    devices = [{k: d.get(k) for k in KEEP} for d in m.get("device")]
    for d in devices:
        if d["device-type"] != "vedge":        # the API calls every WAN edge router "vedge"
            continue
        for name, path in (("omp", "device/omp/peers"), ("bfd", "device/bfd/sessions")):
            try:
                states = collections.Counter(s.get("state", "unknown") for s in m.get(path, deviceId=d["system-ip"]))
                d[name] = dict(states)
            except urllib.error.HTTPError as e:
                d[name] = f"HTTP {e.code}"
    return devices


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("url"); p.add_argument("--user", required=True); p.add_argument("--insecure", action="store_true")
    a = p.parse_args()
    try:
        devices = collect(Manager(a.url, a.user, getpass.getpass(), a.insecure))
    except (PermissionError, urllib.error.URLError) as e:
        sys.exit(f"failed: {e}")
    out = pathlib.Path(__file__).resolve().parent.parent / "evidence/cisco-sandbox.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(devices, indent=1) + "\n")
    for d in devices:
        print(f"site {d['site-id'] or '-':<6} {d['device-type'] or '-':<8} {d['host-name'] or '-':<20} {d['reachability'] or '-':<12} omp={d.get('omp', '-')} bfd={d.get('bfd', '-')}")
    print("saved", out)


if __name__ == "__main__":
    main()
