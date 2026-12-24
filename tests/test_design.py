"""Offline design checks. They prove the configs are consistent, not that a FortiGate accepts them."""
import copy, ipaddress as ip, itertools, pathlib, re, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import pytest, render

SOT, SITES, OUT = render.outputs()
HUB, BRANCHES = SITES[0], SITES[1:]
CONF = {s["name"]: OUT[f"build/{s['name']}.conf"] for s in SITES}
ids = [s["name"] for s in SITES]


def test_no_overlapping_networks():
    nets = [s["lan"] for s in SITES] + SOT["hub"]["ospf_prefixes"] + [t[k] for t in SOT["transports"] for k in ("overlay", "underlay")] + ["10.255.0.0/24"]
    for a, b in itertools.combinations(map(ip.ip_network, nets), 2):
        assert not a.overlaps(b), f"{a} overlaps {b}"


def test_unique_asn_loopback_underlay():
    for vals in ([s["asn"] for s in SITES], [s["loopback"] for s in SITES], [u for s in SITES for u in s["underlay"].values()]):
        assert len(vals) == len(set(vals))
    for s in SITES:
        assert ip.ip_address(s["lan_ip"]) in ip.ip_network(s["lan"])
        for t in SOT["transports"]:
            assert ip.ip_address(s["underlay"][t["name"]]) in ip.ip_network(t["underlay"])


def test_tunnels_mirror_each_other():
    by_ip = {t["local_ip"]: (HUB, t) for t in HUB["tunnels"]}
    for b in BRANCHES:
        assert len(b["tunnels"]) == len(SOT["transports"]) >= 2, "each site needs two paths"
        for t in b["tunnels"]:
            site, m = by_ip[t["peer_ip"]]
            assert m["peer_ip"] == t["local_ip"] and m["psk"] == t["psk"]
            assert m["peer_asn"] == b["asn"] and t["peer_asn"] == site["asn"]
            assert m["remote_gw"] in b["underlay"].values() and t["remote_gw"] in site["underlay"].values()


@pytest.mark.parametrize("name", ids)
def test_config_blocks_balance(name):
    stack = []
    for n, raw in enumerate(CONF[name].splitlines(), 1):
        w = raw.split()
        if not w or w[0].startswith("#"):
            continue
        if w[0] in ("config", "edit"):
            assert w[0] == "config" or stack[-1] == "config", f"line {n}: edit outside config"
            stack.append(w[0])
        elif w[0] in ("next", "end"):
            assert stack.pop() == {"next": "edit", "end": "config"}[w[0]], f"line {n}: wrong {w[0]}"
        else:
            assert w[0] in ("set", "unset") and stack, f"line {n}: {raw}"
    assert not stack


@pytest.mark.parametrize("name", ids)
def test_interface_names_fit_fortios(name):
    for t in next(s for s in SITES if s["name"] == name)["tunnels"]:
        assert len(t["name"]) <= 15


@pytest.mark.parametrize("name", ids)
def test_references_exist(name):
    c = CONF[name]
    maps = set(re.findall(r'^    edit "([A-Z0-9-]+)"', c[c.index("config router route-map"):], re.M))
    used = set(re.findall(r'(?:route-map-in|route-map-out|routemap|route-map) "([^"]+)"', c))
    assert used <= maps, used - maps
    objs = set(re.findall(r'edit "((?:lan|dc|sites)-[^"]+)"', c))
    assert set(re.findall(r'"((?:lan-(?!to)|dc-|sites-)[^"]+)"', c)) <= objs


@pytest.mark.parametrize("s", SITES, ids=ids)
def test_rules_can_fail_over(s):
    """Every rule names all transports to that peer, and its SLA probe covers the same tunnels."""
    peers = {p["name"]: set(p["members"]) for p in s["peers"]}
    for r in s["rules"]:
        assert set(r["members"]) == peers[r["peer"]]


def test_voice_and_business_prefer_different_links():
    names = {t["id"]: t["name"].split("-")[0] for t in BRANCHES[0]["tunnels"]}
    first = {r["name"]: names[r["members"][0]] for r in BRANCHES[0]["rules"]}
    assert first == {"voice": "mpls", "business": "inet"}


def test_hub_accepts_only_each_branchs_own_lan():
    for b in BRANCHES:
        assert HUB["prefix_lists"][f"FROM-{b['name'].upper()}"] == [b["lan"]]
        assert b["prefix_lists"]["TO-HUB"] == [b["lan"]] and b["lan"] not in b["prefix_lists"]["FROM-HUB"]


def test_redistribution_loop_is_tagged():
    c, tag = CONF["hub"], SOT["ospf"]["tag"]
    assert f"set set-tag {tag}" in c
    assert re.search(rf"set action deny\s+set match-tag {tag}", c)
    assert all("config router ospf" not in CONF[b["name"]] for b in BRANCHES)


def test_both_paths_stay_in_the_routing_table():
    for c in CONF.values():
        assert "set ebgp-multipath enable" in c
        assert "local-preference" not in c and "aspath" not in c


def test_no_real_secrets():
    for c in CONF.values():
        assert all(re.fullmatch(r"__PSK_[A-Z0-9_]+__", p) for p in re.findall(r'psksecret "([^"]+)"', c))


def test_adding_a_branch_scales():
    sot = copy.deepcopy(SOT)
    sot["branches"].append(dict(name="br3", asn=65213, loopback="10.255.0.13", lan="10.50.23.0/24", lan_ip="10.50.23.4", underlay=dict(inet="10.50.1.13", mpls="10.50.2.13")))
    sites, links = render.model(sot)
    assert len(sites) == 4 and len(links) == 6 and len({l["net"] for l in links}) == 6
    assert len(sites[0]["tunnels"]) == 6


def test_files_on_disk_are_current():
    for f, t in OUT.items():
        assert (render.ROOT / f).read_text() == t, f"{f} is stale: run python3 render.py"
