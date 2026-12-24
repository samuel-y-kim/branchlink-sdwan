"""Rollout: sites on the new WAN must reach sites still on the old one, and the design must hold at full size. A model, not a device test."""
import copy, ipaddress as ip, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import pytest, render, simulate

SOT = render.outputs()[0]
OLD = "10.50.23.0/24"          # a branch that has not moved yet


def network(sot, failed=()):
    out = render.outputs(sot)[2]
    devs, dc = simulate.load(confs={f[6:-5]: t for f, t in out.items() if f.startswith("build/")})
    return simulate.Network(devs, dc, frozenset(failed))


def variant(**kw):
    return dict(copy.deepcopy(SOT), **kw)


def test_moved_branch_needs_the_legacy_list_to_reach_an_old_site():
    ask = lambda n: n.trace("br1", "corp", simulate.HOST["br1"], "10.50.23.10")[0]
    assert ask(network(variant())) != "delivered"          # the gap this list closes
    assert ask(network(variant(legacy=[OLD]))) == "delivered"


@pytest.mark.parametrize("failed", [(), ("hub",), ("br1:port1",), ("br1:port3",), ("hub:port2",)])
def test_old_and_new_sites_talk_both_ways_during_the_rollout(failed):
    n = network(variant(legacy=[OLD]), failed)
    assert n.trace("br1", "corp", simulate.HOST["br1"], "10.50.23.10")[0] == "delivered"
    assert n.trace("core", "corp", "10.50.23.10", simulate.HOST["br1"])[0] == "delivered"
    assert n.trace("br1", "guest", "192.168.30.50", "10.50.23.10", service="HTTP")[0] != "delivered"


def test_a_moved_branch_must_leave_the_list():
    with pytest.raises(SystemExit):
        render.outputs(variant(legacy=[SOT["branches"][0]["corp"]["lan"]]))


def many(count):
    return [dict(name=f"br{i}", asn=65210 + i, loopback=f"10.255.0.{10 + i}", corp=dict(lan=f"10.50.{20 + i}.0/24", ip=f"10.50.{20 + i}.4"),
                 voice=dict(lan=f"10.50.{120 + i}.0/24", ip=f"10.50.{120 + i}.4"), underlay=dict(inet=f"10.50.1.{10 + i}", mpls=f"10.50.2.{10 + i}"),
                 guest_uplink=f"10.50.3.{10 + i}") for i in range(1, count + 1)]


def test_full_size_32_branches():
    n = network(variant(branches=many(render.MAX_BRANCHES)))
    assert len(n.devs) == render.MAX_BRANCHES + 2
    limit = SOT["bgp"]["max_prefix"]
    for i in range(1, render.MAX_BRANCHES + 1):
        assert n.trace(f"br{i}", "corp", f"10.50.{20 + i}.10", simulate.DC)[0] == "delivered"
        assert n.trace("br1", "corp", "10.50.21.10", f"10.50.{20 + i}.10")[0] == "delivered"
        assert len(n.rib[f"br{i}"]) <= limit["from_hub"]
    down = network(variant(branches=many(render.MAX_BRANCHES)), ("hub",))
    assert all(down.trace(f"br{i}", "corp", f"10.50.{20 + i}.10", simulate.DC)[0] == "delivered" for i in range(1, render.MAX_BRANCHES + 1))


def test_first_two_generated_branches_match_the_real_ones():
    real = [dict(b, guest_uplink=b["guest_uplink"]) for b in SOT["branches"]]
    assert many(2) == real
