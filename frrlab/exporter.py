#!/usr/bin/env python3
"""Serve the lab's own link measurements to Prometheus under the metric names a FortiGate has over SNMP, so the project's alert
rules run unchanged.     exporter.py <state file written by steer.py> [port]
The numbers are measured by the lab's probes. They do not come from a FortiGate or from snmp_exporter."""
import http.server, json, pathlib, sys

STATE = pathlib.Path(sys.argv[1])


def metrics(links):
    o = []
    for name, value in (("fgVpnTunEntStatus", lambda l: 2 if l["alive"] else 1), ("fgVWLHealthCheckLinkPacketLoss", lambda l: l["loss"]), ("fgVWLHealthCheckLinkLatency", lambda l: l["latency"])):
        o.append(f"# TYPE {name} gauge"); o += [f'{name}{{link="{k}"}} {value(l)}' for k, l in links.items()]
    return "\n".join(o) + "\n"


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        try: body, code = metrics(json.loads(STATE.read_text())).encode(), 200
        except (OSError, ValueError) as e: body, code = f"no measurements: {e}\n".encode(), 503
        self.send_response(code); self.send_header("Content-Type", "text/plain; version=0.0.4"); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass


if __name__ == "__main__":
    http.server.ThreadingHTTPServer(("127.0.0.1", int(sys.argv[2]) if len(sys.argv) > 2 else 9116), H).serve_forever()
