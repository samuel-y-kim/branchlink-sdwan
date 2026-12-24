"""Dry run of the Proxmox scripts: every host command is replaced by a recorder, so nothing real is touched."""
import os, pathlib, re, stat, subprocess, sys
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lab"))
from prepare import prepare
SECRETS = {k: f"s3cret{i}" for i, k in enumerate([*(f"PSK_{t}_BR{b}{h}" for t in ("INET", "MPLS") for b in (1, 2) for h in ("", "_HUB2")), "SNMP_AUTH", "SNMP_PRIV", "ADMIN_PW"])}


@pytest.mark.parametrize("site", ["hub", "hub2", "br1", "br2"])
def test_every_placeholder_is_filled(site):
    out = prepare((ROOT / f"build/{site}.conf").read_text(), SECRETS, "ssh-rsa AAAA test")
    assert not re.search(r"__[A-Z]", out) and "ssh-rsa AAAA test" in out


def test_missing_secret_stops():
    with pytest.raises(SystemExit):
        prepare("set psksecret __PSK_NEW__", SECRETS, "k")


def test_scripts_parse():
    for f in ("lab/host.sh", "scripts/lab.sh"):
        subprocess.run(["bash", "-n", ROOT / f], check=True)


@pytest.fixture
def host(tmp_path):
    """A fake Proxmox host. qm keeps VMs as files, so ownership rules can be tested."""
    b, vms, log = tmp_path / "bin", tmp_path / "vms", tmp_path / "log"
    b.mkdir(); vms.mkdir(); (tmp_path / "iso").mkdir()
    def cmd(name, body="exit 0"):
        p = b / name; p.write_text(f'#!/bin/bash\necho "{name} $*" >> {log}\n{body}\n'); p.chmod(p.stat().st_mode | stat.S_IEXEC)
    cmd("qm", f'''f={vms}/$2; case $1 in
 status|config) [ -f $f ] || exit 2; echo "status: running"; cat $f ;;
 create) echo "tags: branchlink" > $f ;; destroy) rm $f ;; esac''')
    cmd("ssh", '''case "$*" in *"ipsec tunnel summary"*) for i in 1 2 3 4; do echo "t$i selectors(total,up): 1/1"; done;; esac''')
    cmd("free", 'echo "Mem: 64000 1 1 1 1 40000"'); cmd("egrep", "echo 8"); cmd("id", "echo 0")
    cmd("ip", '[ "$1 $2" = "link show" ] && exit 1; [ "$*" = "route show default" ] && echo "default via 1.1.1.1 dev eth0"; exit 0')
    cmd("iptables", '[[ " $* " == *" -C "* ]] && exit 1; exit 0')
    cmd("genisoimage", 'while [ $# -gt 1 ]; do [ "$1" = -o ] && touch "$2"; shift; done')
    for n in ("bridge", "sysctl", "systemctl", "dpkg", "pgrep", "pkill", "chown", "tc", "apt-get", "sleep"):
        cmd(n)
    d = tmp_path / "bl"; (d / "lic").mkdir(parents=True); (d / "fortios.qcow2").touch()
    for s in ("hub", "br1", "br2"):
        (d / "lic" / f"{s}.lic").write_text("x")
    key = tmp_path / "key"; pathlib.Path(f"{key}.pub").write_text("ssh-rsa AAAA t")
    env = dict(os.environ, PATH=f"{b}:{os.environ['PATH']}", BL_DIR=str(d), BL_KEY=str(key), BL_ISO=str(tmp_path / "iso"), BL_ROOT=str(tmp_path / "root"))
    def run(mode):
        r = subprocess.run(["bash", ROOT / "lab/host.sh", mode], env=env, capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout + r.stderr
    run.vms, run.dir, run.log = vms, d, lambda: log.read_text() if log.exists() else ""
    return run


def test_up_then_down_leaves_no_vms(host):
    rc, out = host("up")
    assert rc == 0, out
    assert sorted(p.name for p in host.vms.iterdir()) == ["610", "611", "612"]
    creates = [l for l in host.log().splitlines() if l.startswith("qm create")]
    assert len(creates) == 3 and "bridge=blguest" not in creates[0] and all("bridge=blguest" in c for c in creates[1:])
    secrets = (host.dir / "secrets").read_text()
    assert oct((host.dir / "secrets").stat().st_mode)[-3:] == "600"
    assert not any(l.split("=")[1] in out + host.log() for l in secrets.split()), "a secret was printed"
    assert host("down")[0] == 0 and not list(host.vms.iterdir())


def test_second_hub_joins_with_a_fourth_license(host):
    (host.dir / "lic" / "hub2.lic").write_text("x")
    rc, out = host("up")
    assert rc == 0, out
    assert (host.vms / "613").exists()
    assert host("down")[0] == 0 and not list(host.vms.iterdir())


def test_missing_license_creates_nothing(host):
    (host.dir / "lic" / "br2.lic").unlink()
    rc, out = host("up")
    assert rc != 0 and "br2.lic" in out and "qm create" not in host.log() and "netns add" not in host.log()


def test_never_touches_someone_elses_vm(host):
    (host.vms / "611").write_text("tags: production")
    assert host("up")[0] != 0
    host("down")
    assert (host.vms / "611").exists()
