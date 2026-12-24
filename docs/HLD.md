# High-level design

## Requirements

| # | Requirement | How the design meets it |
|---|---|---|
| 1 | A site survives the loss of one transport | Two IPsec tunnels per branch, one per transport |
| 2 | Voice leaves a poor link before it fails | SLA probe per tunnel: 100 ms latency, 30 ms jitter, 2% loss |
| 3 | Both links carry traffic in normal operation | Voice prefers `mpls`, business traffic prefers `inet` |
| 4 | A branch cannot inject another site's routes | Hub accepts only that branch's own LAN |
| 5 | Data center routes reach branches | OSPF to BGP at the hub, filtered |
| 6 | A new branch is a small, reviewed change | One line in `sot.yml`; CI checks the result |

## Decisions

**Hub and spoke, with branch-to-branch through the hub.** Two tunnels per branch, and one place to inspect and log traffic.
The cost is extra latency between branches. Direct shortcuts (ADVPN) are the next step if that traffic grows.

**eBGP over the tunnels, one ASN per site.** AS-path loop prevention comes for free, and policy sits at each site edge.
iBGP would need route reflection at the hub.

**BGP keeps both paths equal; SD-WAN picks the link.** An SD-WAN rule can only use a tunnel that has a valid route to
the destination. If local preference or AS-path prepending made one path better, the other would leave the routing table and the rules
could not use it. So `ebgp-multipath` is on, and route maps filter routes but do not rank them.

**Tagged redistribution.** Branch routes entering OSPF get tag 65210. Anything with that tag is refused on the way back
into BGP, so a second hub could be added without a routing loop.

**Probes target the peer's loopback.** A probe to the tunnel address would miss a failure inside the far device.

**QoS on egress.** Voice (DSCP EF) has guaranteed bandwidth at high priority. DSCP markings are honoured only as far as the provider
honours them, which must be confirmed per carrier.

## Failure behavior expected (to be measured in phase 3)

| Failure | Detected by | Expected result |
|---|---|---|
| Transport loses packets or slows | SLA probe | Only traffic with a failed SLA moves |
| Transport down | Probe, 5 × 500 ms | Traffic moves after about 2.5 s |
| BGP session lost | 15 s hold time | Routes withdrawn |
| Hub down | - | **Branches lose the WAN: single hub is a known limit** |

## Limits

- One hub, one FortiGate per site. Production needs an HA pair per critical site and a second hub.
- `mpls` is a second subnet that stands in for a private WAN. No provider MPLS or label switching is involved.
- Pre-shared keys. Production should use certificates.
- Firewall policies between sites allow all services so routing can be tested first. Tighten per application before real use.
