# Low-level design (generated)

Generated from `sot.yml` by `render.py`. Change the source file, not this page.

## Sites

| Site | ASN | Router ID | Corp VLAN | Voice VLAN | Guest uplink | inet (port1) | mpls (port3) |
|---|---|---|---|---|---|---|---|
| hub | 65210 | 10.255.0.1 | 10.50.10.0/24 | 10.50.110.0/24 | - | 10.50.1.4 | 10.50.2.4 |
| br1 | 65211 | 10.255.0.11 | 10.50.21.0/24 | 10.50.121.0/24 | 10.50.3.11 | 10.50.1.11 | 10.50.2.11 |
| br2 | 65212 | 10.255.0.12 | 10.50.22.0/24 | 10.50.122.0/24 | 10.50.3.12 | 10.50.1.12 | 10.50.2.12 |

## Segments

| Segment | VLAN | VRF | Reaches |
|---|---|---|---|
| corp | 10 | 0 | All sites, data center, internet with NAT |
| voice | 20 | 0 | All sites, data center, internet with NAT |
| guest | 30 | 30 | Internet only, through its own uplink with NAT |

## Overlay tunnels

| Branch | Transport | Subnet | Hub IP | Branch IP |
|---|---|---|---|---|
| br1 | inet | 10.255.1.0/30 | 10.255.1.1 | 10.255.1.2 |
| br1 | mpls | 10.255.2.0/30 | 10.255.2.1 | 10.255.2.2 |
| br2 | inet | 10.255.1.4/30 | 10.255.1.5 | 10.255.1.6 |
| br2 | mpls | 10.255.2.4/30 | 10.255.2.5 | 10.255.2.6 |

## SD-WAN rules

| Site | Rule | Match ToS | SLA probe | Tunnel order |
|---|---|---|---|---|
| hub | voice-br1 | 0xb8 | sla-br1 | mpls-br1 → inet-br1 |
| hub | business-br1 | any | sla-br1 | inet-br1 → mpls-br1 |
| hub | voice-br2 | 0xb8 | sla-br2 | mpls-br2 → inet-br2 |
| hub | business-br2 | any | sla-br2 | inet-br2 → mpls-br2 |
| br1 | voice | 0xb8 | sla-hub | mpls-hub → inet-hub |
| br1 | business | any | sla-hub | inet-hub → mpls-hub |
| br2 | voice | 0xb8 | sla-hub | mpls-hub → inet-hub |
| br2 | business | any | sla-hub | inet-hub → mpls-hub |

## Route policy

| Site | Prefix list / route map | Permits |
|---|---|---|
| hub | FROM-BR1 | 10.50.21.0/24, 10.50.121.0/24, 10.255.0.11/32 |
| hub | FROM-BR2 | 10.50.22.0/24, 10.50.122.0/24, 10.255.0.12/32 |
| hub | TO-BRANCHES | 10.50.10.0/24, 10.50.110.0/24, 10.255.0.1/32, 172.16.10.0/24, 172.16.20.0/24, 10.50.21.0/24, 10.50.121.0/24, 10.255.0.11/32, 10.50.22.0/24, 10.50.122.0/24, 10.255.0.12/32 |
| hub | BGP-TO-OSPF | 10.50.21.0/24, 10.50.121.0/24, 10.255.0.11/32, 10.50.22.0/24, 10.50.122.0/24, 10.255.0.12/32 |
| hub | DC-PREFIXES | 172.16.10.0/24, 172.16.20.0/24 |
| br1 | FROM-HUB | 10.50.10.0/24, 10.50.110.0/24, 10.255.0.1/32, 172.16.10.0/24, 172.16.20.0/24, 10.50.22.0/24, 10.50.122.0/24, 10.255.0.12/32 |
| br1 | TO-HUB | 10.50.21.0/24, 10.50.121.0/24, 10.255.0.11/32 |
| br2 | FROM-HUB | 10.50.10.0/24, 10.50.110.0/24, 10.255.0.1/32, 172.16.10.0/24, 172.16.20.0/24, 10.50.21.0/24, 10.50.121.0/24, 10.255.0.11/32 |
| br2 | TO-HUB | 10.50.22.0/24, 10.50.122.0/24, 10.255.0.12/32 |
