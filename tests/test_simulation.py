"""The simulator must pass on our configs, and must notice faults planted in them."""
import pathlib, re, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import pytest, simulate


def test_no_broken_expectations_up_to_three_failures():
    _, _, rows, broken = simulate.run(3)
    assert not broken, broken[:5]
    assert [n for _, n, _ in rows] == [1, 12, 66, 220] and rows[1][1] == rows[1][2]


def test_report_is_current():
    assert (simulate.ROOT / "docs/simulation.md").read_text() == simulate.report()[0]


def links(edit=lambda n, t: t):
    devs, dc = simulate.load(edit); s = simulate.Network(devs, dc)
    dst = simulate.ip.ip_address(simulate.DC)
    return [s.egress(s.devs["br1"], dst, tos)[1] for tos in ("0xb8", "0x00")]


def test_healthy_network_uses_the_preferred_links():
    assert links() == ["mpls-hub", "inet-hub"]
    assert links(lambda n, t: t.replace("set ebgp-multipath enable", "")) != ["mpls-hub", "inet-hub"], "multipath fault not noticed"


def swap_rules(n, t):
    """Give branch 1 its hub 2 rules first."""
    if n != "br1":
        return t
    a, b = re.search(r"    config service\n(.*?)\n    end", t, re.S).span(1)
    r = re.split(r"(?=^        edit \d+$)", t[a:b] + "\n", flags=re.M)[1:]
    return t[:a] + "".join(r[2:] + r[:2]).rstrip("\n") + t[b:]


FAULTS = {
    "core prefers the other hub": lambda n, t: t.replace("set metric 100", "set metric 5"),
    "branch rules prefer the other hub": swap_rules,
    "no blackhole routes": lambda n, t: t.replace("set blackhole enable", 'set device "port1"'),
    "wrong key on one tunnel pair": lambda n, t: t.replace("__PSK_INET_BR1__", "typo").replace("__PSK_MPLS_BR1__", "typo") if n == "br1" else t,
    "wrong AS number": lambda n, t: t.replace("set remote-as 65210", "set remote-as 65299") if n == "br2" else t,
    "hub filter drops a branch": lambda n, t: t.replace("set prefix 10.50.21.0 255.255.255.0", "set prefix 10.50.99.0 255.255.255.0") if n == "hub" else t,
    "firewall rule missing": lambda n, t: t.replace('set srcintf "overlay"\n        set dstintf "overlay"', 'set srcintf "port4"\n        set dstintf "overlay"'),
    "guest joined to the company network": lambda n, t: t.replace("        set vrf 30\n", "").replace('set srcintf "inside"', 'set srcintf "any"').replace('set srcaddr "site-br', 'set srcaddr "all" "site-br'),
}


@pytest.mark.parametrize("fault", FAULTS)
def test_planted_fault_is_noticed(fault):
    edit = FAULTS[fault]
    assert any(edit(n, (simulate.ROOT / f"build/{n}.conf").read_text()) != (simulate.ROOT / f"build/{n}.conf").read_text() for n in ("hub", "hub2", "br1", "br2")), "fault was not planted"
    assert simulate.run(2, edit)[3]
