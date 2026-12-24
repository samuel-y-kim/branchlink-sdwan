# High-level design

## Requirements

| # | Requirement | How the design meets it |
|---|---|---|
| 1 | A site survives the loss of one transport or one hub | Two IPsec tunnels per branch to each of two hubs |
| 2 | Voice leaves a poor link before it fails | SLA probe per tunnel: 100 ms latency, 30 ms jitter, 2% loss |
| 3 | Both links carry traffic in normal operation | Voice prefers `mpls`, business traffic prefers `inet` |
| 4 | A branch cannot inject another site's routes | Hub accepts only that branch's own LAN |
| 5 | Data center routes reach branches | OSPF to BGP at the hub, filtered |
| 6 | A new branch is a small, reviewed change | One line in `sot.yml`; CI checks the result |
| 7 | Guests never reach company networks | Guest VLAN in its own VRF, with its own internet uplink |
| 8 | Internet traffic does not cross the WAN | Local breakout with source NAT at each site |
| 9 | Operations sees a problem before users call | SNMPv3 polling, syslog, and alerts at the same limits SD-WAN uses |

## Decisions

**Hub and spoke, with branch-to-branch through the hub.** Four tunnels per branch, and one place to inspect and log traffic.
The cost is extra latency between branches. Direct shortcuts (ADVPN) are the next step if that traffic grows.

**Two hubs, used in order and never mixed.** Both hubs sit in the data center. Each branch has its own set of rules per hub, and hub 2's rules
apply only when no tunnel to hub 1 is alive. The core prefers the same hub through the OSPF metric (10 against 100), so replies come back through
the firewall that holds the session. Sharing load across both hubs would need session synchronization between them.

**The hubs share AS 65210.** Paths through either hub have the same length and neighbor AS, so BGP can keep them all installed.

**eBGP over the tunnels, one ASN per site.** AS-path loop prevention comes for free, and policy sits at each site edge.
iBGP would need route reflection at the hub.

**BGP keeps both paths equal; SD-WAN picks the link.** An SD-WAN rule can only use a tunnel that has a valid route to
the destination. If local preference or AS-path prepending made one path better, the other would leave the routing table and the rules
could not use it. So `ebgp-multipath` is on, and route maps filter routes but do not rank them.

**Tagged redistribution.** Branch routes entering OSPF get tag 65210. Anything with that tag is refused on the way back
into BGP, which is what makes two hubs safe: neither can feed the other's branch routes back to the branches.

**Three VLANs, two VRFs.** Corp (10) and voice (20) share VRF 0. Guest (30) sits in VRF 30 with only its own uplink, so it has no
route to company networks even if a firewall rule is wrong. Every branch reuses the same guest range, because it is never advertised.
Carrying several VRFs across the overlay (one BGP table per customer or department) is a later extension.

**Sites on the old WAN are listed until they move.** During a rollout the hubs also pass the networks in `legacy` to the branches, so moved and unmoved
sites can talk through the data center. The list shrinks with each cutover ([migration plan](migration-plan.md)).

**NAT only at the internet edge.** Site-to-site traffic keeps its real addresses, which keeps logs and troubleshooting simple.

**Blackhole routes for company ranges.** With local breakout there is a default route to the internet. If both tunnels fail,
company traffic would follow it. Blackholes for 10.0.0.0/8 and 172.16.0.0/12 at distance 254 drop it instead.

**Probes target the peer's loopback.** A probe to the tunnel address would miss a failure inside the far device.

**QoS on egress.** Voice (DSCP EF) has guaranteed bandwidth at high priority. DSCP markings are honoured only as far as the provider
honours them, which must be confirmed per carrier.

## Failure behavior expected (to be measured in phase 3)

| Failure | Detected by | Expected result |
|---|---|---|
| Transport loses packets or slows | SLA probe | Only traffic with a failed SLA moves |
| Transport down | Probe, 5 × 500 ms | Traffic moves after about 2.5 s |
| BGP session lost | 15 s hold time | Routes withdrawn |
| Hub 1 down | Probes (about 2.5 s) at the branch, OSPF dead timer (12 s) at the core | Traffic moves to hub 2 within about 15 s; open sessions restart |
| Both hubs, or the data center, down | - | **Branches lose the WAN: one data center is a known limit** |

## Limits

- Both hubs are in one data center. A second site would remove that risk.
- One FortiGate per branch. Critical branches need an HA pair.
- If only one branch loses hub 1, replies to it can use the wrong hub until BGP withdraws the routes (up to 15 s).
- `mpls` is a second subnet that stands in for a private WAN. The WAN lab (`docs/wan-lab-results.md`) runs a real MPLS VPN instead.
- VLAN tags do not pass between Azure VMs. The segment tests need a host that carries tagged frames, such as the CallOps Proxmox host.
- Local breakout allows only DNS and web traffic, without deep inspection.
- Pre-shared keys. Production should use certificates.
- Firewall policies between sites allow all services so routing can be tested first. Tighten per application before real use.
