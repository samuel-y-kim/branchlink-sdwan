"""Checks on the FortiGate-to-FRR conversion. The lab itself needs root and FRR, and runs in CI (routing-lab)."""
import pathlib, re, subprocess, sys
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "frrlab"))
import convert

CONF = {n: convert.frr(d) for n, d in convert.DEVS.items()}


def test_every_route_map_used_is_defined():
    for n, c in CONF.items():
        used = set(re.findall(r"route-map (\S+) (?:in|out)$", c, re.M)) | set(re.findall(r"redistribute .*route-map (\S+)$", c, re.M))
        assert used and used <= set(re.findall(r"^route-map (\S+) (?:permit|deny)", c, re.M)), n
        assert set(re.findall(r"match ip address prefix-list (\S+)", c)) <= set(re.findall(r"^ip prefix-list (\S+)", c, re.M)), n


def test_policy_survives_conversion():
    hub, br = CONF["hub"], CONF["br1"]
    assert "route-map OSPF-TO-BGP deny 10\n match tag 65210" in hub and " set tag 65210" in hub
    assert " redistribute bgp metric 10 route-map BGP-TO-OSPF" in hub and " redistribute bgp metric 100 route-map BGP-TO-OSPF" in CONF["hub2"]
    assert "maximum-paths 8" in br and "ip route 10.0.0.0/8 blackhole 254" in br and br.count("remote-as 65210") == 4
    assert "router ospf" not in br and "192.168.30" not in br


def test_tunnel_names_match_the_wiring_in_the_script():
    """lab.sh builds each pair from the hub and names the far end <transport>-<hub>."""
    ends = {(n, l.split()[0]): l.split()[3] for n, d in convert.DEVS.items() for l in convert.addresses(d).splitlines() if " tunnel " in l}
    assert len(ends) == 16
    for (n, i), far in ends.items():
        if n.startswith("hub"):
            assert ends[far, f"{i.split('-')[0]}-{n}"] == n


def test_script_parses():
    subprocess.run(["bash", "-n", ROOT / "frrlab/lab.sh"], check=True)
