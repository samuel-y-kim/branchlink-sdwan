"""The Cisco reader against a stand-in for SD-WAN Manager. It proves the script, not the product."""
import http.server, json, pathlib, sys, threading
import pytest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "vendors"))
import sandbox

DATA = {
    "/dataservice/device": [
        {"host-name": "ctrl", "system-ip": "1.1.1.1", "site-id": "100", "device-type": "vsmart", "secret": "x"},
        {"host-name": "edge", "system-ip": "1.1.1.2", "site-id": "200", "device-type": "vedge"}],
    "/dataservice/device/omp/peers?deviceId=1.1.1.2": [{"state": "up"}],
    "/dataservice/device/bfd/sessions?deviceId=1.1.1.2": [{"state": "up"}, {"state": "up"}, {"state": "down"}]}


@pytest.fixture
def manager():
    class H(http.server.BaseHTTPRequestHandler):
        posts = []
        def log_message(self, *a): pass
        def reply(self, body, cookie=None):
            self.send_response(200)
            if cookie: self.send_header("Set-Cookie", cookie)
            self.end_headers(); self.wfile.write(body)
        def do_POST(self):
            H.posts.append(self.path)
            ok = b"j_password=good" in self.rfile.read(int(self.headers["Content-Length"]))
            self.reply(b"" if ok else b"<html>login</html>", "JSESSIONID=1" if ok else None)
        def do_GET(self):
            assert "JSESSIONID=1" in self.headers.get("Cookie", "")
            self.reply(json.dumps({"data": DATA[self.path]}).encode())
    s = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}", H
    s.shutdown()


def test_reads_sites_and_sessions_and_changes_nothing(manager):
    url, h = manager
    ctrl, edge = sandbox.collect(sandbox.Manager(url, "u", "good"))
    assert ctrl["site-id"] == "100" and "secret" not in ctrl and "omp" not in ctrl
    assert edge["omp"] == {"up": 1} and edge["bfd"] == {"up": 2, "down": 1}
    assert h.posts == ["/j_security_check"]


def test_wrong_password_is_reported(manager):
    with pytest.raises(PermissionError):
        sandbox.Manager(manager[0], "u", "bad")
