# Acceptance test plan

Status: not run. Save output under `evidence/T<n>/` and record the result here.

| # | Test | How | Pass | Result |
|---|---|---|---|---|
| T1 | Tunnels up | `get vpn ipsec tunnel summary` | 4 of 4 at each hub | |
| T2 | BGP up, routes correct | `get router info bgp summary`, `get router info routing-table bgp` | 4 sessions; each hub shows two next hops per branch | |
| T3 | Rules choose the right link | `diagnose sys sdwan service4`, traffic marked EF and unmarked | Voice on `mpls`, business on `inet` | |
| T4 | Brownout | `tc netem` on the transport path: 20% loss on `mpls` | Voice moves to `inet`; tunnel stays up | |
| T5 | Blackout | Cut one transport on the host during a 10/s ping | 5 s or less of loss | |
| T6 | Failback | Remove the fault | Voice returns after the recovery count, no flapping | |
| T7 | Route leak | Advertise br2's LAN from br1 | Hub rejects it | |
| T8 | Redistribution loop | Check tag 65210 in OSPF and BGP | Tagged routes never return to BGP | |
| T9 | QoS | iperf3 fills the link while voice-marked UDP runs | Voice loss below 1% | |
| T10 | Packet proof | `diagnose sniffer packet any 'udp port 4500 or esp' 4` during T5 | Capture shows the switch between tunnels | |
| T11 | Guest isolation | From guest, reach corp, voice, DC and the hub; then a website | Only the website works | |
| T12 | NAT | Capture on the internet port during web access | Source is the site's uplink address; site-to-site traffic is not translated | |
| T13 | No leak when the WAN is down | Shut both tunnels, ping the DC, capture on the internet port | No company-range packets leave | |
| T14 | Monitoring | Shut one tunnel, then add 150 ms delay | TunnelDown and WanLatencyHigh fire, then clear | |
| T15 | Hub failure | Power off hub 1 during a 10/s ping (needs the fourth license) | 20 s or less of loss; traffic uses hub 2 | |
