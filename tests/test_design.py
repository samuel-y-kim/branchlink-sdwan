"""Offline design checks. They prove the configs are consistent, not that a FortiGate accepts them."""
import copy, ipaddress as ip, itertools, pathlib, re, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import pytest, render

SOT, SITES, OUT = render.outputs()
HUBS, BRANCHES = [s for s in SITES if s["is_hub"]], [s for s in SITES if not s["is_hub"]]
HUB = HUBS[0]
CONF = {s["name"]: OUT[f"build/{s['name']}.conf"] for s in SITES}
ids = [s["name"] for s in SITES]


def test_no_overlapping_networks():
    nets = [s[k]["lan"] for s in [HUB, *BRANCHES] for k in ("corp", "voice")] + [SOT["segments"]["guest"][k] for k in ("lan", "uplink")] + SOT["dc"]["prefixes"] + [t[k] for t in SOT["transports"] for k in ("overlay", "underlay")] + ["10.255.0.0/24"]
    for a, b in itertools.combinations(map(ip.ip_network, nets), 2):
        assert not a.overlaps(b), f"{a} overlaps {b}"


def test_unique_asn_loopback_underlay():
    for vals in ([s["asn"] for s in [HUB, *BRANCHES]], [s["corp"]["ip"] for s in SITES], [s["loopback"] for s in SITES], [u for s in SITES for u in s["underlay"].values()]):
        assert len(vals) == len(set(vals))
    for s in SITES:
        for k in ("corp", "voice"):
            assert ip.ip_address(s[k]["ip"]) in ip.ip_network(s[k]["lan"])
        for t in SOT["transports"]:
            assert ip.ip_address(s["underlay"][t["name"]]) in ip.ip_network(t["underlay"])


def test_tunnels_mirror_each_other():
    by_ip = {t["local_ip"]: (h, t) for h in HUBS for t in h["tunnels"]}
    assert len(by_ip) == len(HUBS) * len(BRANCHES) * len(SOT["transports"])
    for b in BRANCHES:
        assert len(b["tunnels"]) == len(HUBS) * len(SOT["transports"]) and len(SOT["transports"]) >= 2, "each site needs two paths to each hub"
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
    objs = set(re.findall(r'edit "((?:corp|voice|dc|site)-[^"]+)"', c))
    used = {x for l in c.splitlines() if re.match(r"\s*set (member|dst|srcaddr|dstaddr) ", l) for x in re.findall(r'"([^"]+)"', l)}
    assert used - {"all", "sdwan-loopbacks", "monitoring"} <= objs


@pytest.mark.parametrize("s", SITES, ids=ids)
def test_rules_can_fail_over(s):
    """Every rule names all transports to that peer, and its SLA probe covers the same tunnels."""
    peers = {p["name"]: set(p["members"]) for p in s["peers"]}
    for r in s["rules"]:
        assert set(r["members"]) == peers[r["peer"]]


def test_voice_and_business_prefer_different_links():
    names = {t["id"]: t["name"].split("-")[0] for t in BRANCHES[0]["tunnels"]}
    first = {r["name"]: names[r["members"][0]] for r in BRANCHES[0]["rules"]}
    assert first == {f"{a}-{h['name']}": t for h in HUBS for a, t in (("voice", "mpls"), ("business", "inet"))}


def test_hub_accepts_only_each_branchs_own_lan():
    for b in BRANCHES:
        own = [b["corp"]["lan"], b["voice"]["lan"], b["loopback"] + "/32"]
        assert all(h["prefix_lists"][f"FROM-{b['name'].upper()}"] == own for h in HUBS)
        assert b["prefix_lists"]["TO-HUB"] == own and not set(own) & set(b["prefix_lists"]["FROM-HUB"])


def test_redistribution_loop_is_tagged():
    tag = SOT["ospf"]["tag"]
    for h in HUBS:
        c = CONF[h["name"]]
        assert f"set set-tag {tag}" in c and re.search(rf"set action deny\s+set match-tag {tag}", c)
    assert all("config router ospf" not in CONF[b["name"]] for b in BRANCHES)


def test_both_paths_stay_in_the_routing_table():
    for c in CONF.values():
        assert "set ebgp-multipath enable" in c
        assert "local-preference" not in c and "aspath" not in c


def test_no_real_secrets():
    for c in CONF.values():
        assert all(re.fullmatch(r"__(PSK|SNMP)_[A-Z0-9_]+__", p) for p in re.findall(r'(?:psksecret|-pwd) "([^"]+)"', c))


def test_adding_a_branch_scales():
    sot = copy.deepcopy(SOT)
    sot["branches"].append(dict(name="br3", asn=65213, loopback="10.255.0.13", corp=dict(lan="10.50.23.0/24", ip="10.50.23.4"), voice=dict(lan="10.50.123.0/24", ip="10.50.123.4"), guest_uplink="10.50.3.13", underlay=dict(inet="10.50.1.13", mpls="10.50.2.13")))
    sites, links = render.model(sot)
    assert len(sites) == 5 and len(links) == 12 and len({l["net"] for l in links}) == 12
    assert len(sites[0]["tunnels"]) == len(sites[1]["tunnels"]) == 6


def block(conf, start):
    """Text of one top-level config section."""
    return re.search(rf"^{re.escape(start)}\n(.*?)^end$", conf, re.M | re.S).group(1)


def policies(conf):
    out = {}
    for body in re.findall(r"^    edit \d+\n(.*?)^    next$", block(conf, "config firewall policy"), re.M | re.S):
        out[re.search(r'set name "([^"]+)"', body).group(1)] = body
    return out


def test_guest_is_isolated():
    g = SOT["segments"]["guest"]
    for b in BRANCHES:
        c, pol = CONF[b["name"]], policies(CONF[b["name"]])
        for i in ("guest", g["uplink_port"]):
            assert re.search(rf'edit "{i}"\n(?:        set .*\n)*?        set vrf {g["vrf"]}\n', c), i
        assert [n for n, p in pol.items() if '"guest"' in p] == ["guest-to-internet"]
        assert f'set dstintf "{g["uplink_port"]}"' in pol["guest-to-internet"]
        assert "guest" not in block(c, "config system zone")
    for s in SITES:
        assert all(g["lan"] not in p for p in s["prefix_lists"].values()), "guest network advertised"
    assert all('edit "guest"' not in CONF[h["name"]] for h in HUBS)


def test_nat_only_toward_the_internet():
    for name, c in CONF.items():
        nat = {n for n, p in policies(c).items() if "set nat enable" in p}
        assert nat == ({"inside-to-internet"} if name.startswith("hub") else {"inside-to-internet", "guest-to-internet"})


def test_company_traffic_cannot_leak_to_the_internet():
    """If every tunnel is down, company ranges hit a blackhole and not the default route."""
    holes = [ip.ip_network(b) for b in SOT["blackholes"]]
    for s in SITES:
        for p in {x for v in s["prefix_lists"].values() for x in v}:
            assert any(ip.ip_network(p).subnet_of(h) for h in holes), p
        assert CONF[s["name"]].count("set blackhole enable") == len(holes)


def test_monitoring_matches_the_design():
    import yaml
    rules = {r["alert"]: r for g in yaml.safe_load(OUT["monitoring/alerts.yml"])["groups"] for r in g["rules"]}
    assert rules["WanLatencyHigh"]["expr"].endswith(f"> {SOT['sla']['latency_ms']}")
    assert rules["WanLossHigh"]["expr"].endswith(f"> {SOT['sla']['loss_pct']}")
    job = yaml.safe_load(OUT["monitoring/prometheus.yml"])["scrape_configs"][0]
    assert job["static_configs"][0]["targets"] == [s["loopback"] for s in SITES]
    for c in CONF.values():
        p = policies(c)["snmp-polling"]
        assert 'set srcaddr "monitoring"' in p and 'set service "SNMP"' in p
        assert "set security-level auth-priv" in c
    assert any(ip.ip_address(SOT["monitoring"]["server"]) in ip.ip_network(p) for p in SOT["dc"]["prefixes"])


def test_hub_failover_is_ordered_and_symmetric():
    """Branches and the core must pick the same hub, or replies reach a firewall with no session."""
    order = [h["name"] for h in sorted(HUBS, key=lambda h: h["ospf_metric"])]
    assert order == [h["name"] for h in HUBS] == [h["name"] for h in sorted(HUBS, key=lambda h: -h["vrrp_priority"])]
    assert len({h["ospf_metric"] for h in HUBS}) == len(HUBS)
    for b in BRANCHES:
        by_id = {t["id"]: t["name"].split("-")[1] for t in b["tunnels"]}
        seen = []
        for r in b["rules"]:
            hubs = {by_id[m] for m in r["members"]}
            assert hubs == {r["peer"]}, "a rule mixes hubs"
            if r["peer"] not in seen:
                seen.append(r["peer"])
            assert r["peer"] == seen[-1], "a later hub's rule comes before an earlier hub's"
        assert seen == order
    assert SOT["ospf"]["dead"] <= SOT["bgp"]["holdtime"]


def test_each_tunnel_has_its_own_key():
    keys = [t["psk"] for b in BRANCHES for t in b["tunnels"]]
    assert len(keys) == len(set(keys))


def test_bgp_prefix_limits_hold_at_full_size():
    """One limit of 20 used to shut down every branch once the seventh was added."""
    import capacity
    assert not capacity.plan()[1]
    lim, base = SOT["bgp"]["max_prefix"], 3 + len(SOT["dc"]["prefixes"])
    assert lim["from_hub"] >= base + 3 * render.MAX_BRANCHES
    assert f"set maximum-prefix {lim['from_hub']}" in CONF["br1"] and f"set maximum-prefix {lim['from_branch']}" in CONF["hub"]


def test_files_on_disk_are_current():
    for f, t in OUT.items():
        assert (render.ROOT / f).read_text() == t, f"{f} is stale: run python3 render.py"


def test_cisco_translation_matches_the_design():
    sys.path.insert(0, str(render.ROOT / "vendors"))
    import render_vendors
    t = render_vendors.cisco()
    assert (render.ROOT / "vendors/cisco-policy.txt").read_text() == t
    assert f"latency {SOT['sla']['latency_ms']}" in t and "dscp 46" in t
    assert t.index("preferred-color mpls") < t.index("preferred-color biz-internet")
