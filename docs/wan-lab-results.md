# WAN lab results

2026-12-24, GitHub Actions, commit `d0584c6`. **23 of 23 passed.** Repeated on every push (job `wan-lab`).

Linux and FRR stand in for the vendor devices. Link steering is `frrlab/steer.py`, a small program that uses the SLA numbers and preferences from
`sot.yml`. It is not FortiGate SD-WAN. IPsec uses static lab keys, so the IKE key exchange is not tested.

```text
corp, voice, guest - sw2 = two links = sw1 - br - internet ------------------- hub - data center
                                              \ MPLS VPN: pe1 - p - pe2 /
```

| # | Test | Result |
|---|---|---|
| W1 | MPLS label exchange (LDP) in the provider core | 2 of 2 neighbors |
| W2 | Branch reaches hub across the MPLS VPN | 0% packet loss |
| W3 | Customer packets carry transport and VPN labels | 3 packets with two labels |
| W4 | Provider core has no customer routes | 0 customer routes on P |
| W5 | Host reaches the data center through IPsec | corp VLAN to 172.16.10.1 |
| W6 | Each application uses its preferred link | voice on mpls, business on inet |
| W7 | Provider sees only encrypted traffic | 19 ESP packets, 0 readable |
| W8 | One trunk carries three tagged VLANs | vlan 10 vlan 20 vlan 30 |
| W9 | Spanning tree blocks the spare uplink, then uses it | 1 port blocked, 6.4 s to recover |
| W10 | Guest VRF reaches only the internet | 0 of 4 company addresses, internet yes |
| W11 | NAT hides inside addresses, each segment on its own uplink | company 3, guest 3, untranslated 0 |
| W12 | 20% loss on MPLS: voice moves while the tunnel is still up | 0.9 s |
| W13 | Voice returns to MPLS after recovery | 10.0 s |
| W14 | Internet link silently dead: business traffic moves to MPLS | was on inet, 1.0 s without replies (target about 2.5 s) |
| W15 | QoS protects voice on an overloaded link | voice lost 0%, bulk lost 67.1% |
| W16 | Firewall stops connections from the internet | inside host open before, closed after |
| W17 | Local internet access: web allowed, mail refused | mail port open before, closed after; web open |
| W18 | Firewall lets business through, in both directions | to DC open, from DC open; guest reaches the web, not the DC |
| W19 | A healthy network raises no alert | none |
| W20 | Packet loss on MPLS raises the loss alert, naming the link | 7.8 s, only `WanLossHigh` for mpls |
| W21 | The alert clears by itself after recovery | 10.0 s |
| W22 | A dead internet link raises the tunnel alert | 4.0 s, only `TunnelDown` for inet |
| W23 | Losing contact with the branch raises an alert, not silence | 2.9 s |

## Notes

- **W12** depends on chance, because the loss is random: 0.9 to 9.2 s over five runs.
- **W14** beats the 2.5 s design target because the lab judges loss over 20 probes, so one lost probe already breaks the 2% limit. A FortiGate has its own
  averaging and must be measured separately.
- **W15** offered 30 Mbit/s of bulk traffic to a 10 Mbit/s port. Bulk loss was 67% to 87% over four runs. Voice lost nothing in any of them.
- **W16 to W18** use `frrlab/firewall.py`, which converts the policies in `build/br1.conf` to iptables. Each block is shown to be open first, so a pass means the rule did it.
  They prove the policy, not the FortiGate's firewall engine. The policy between sites is still wide open (risk R3), and DNS was not tested.
- **W19 to W23** run Prometheus with the project's own rules on the lab's measurements. Waiting times are shortened from minutes to seconds. The real waiting times are
  checked with `promtool` in `monitoring/alerts.test.yml`. SNMP polling of a FortiGate, latency and BGP alerts were not tested live.

## Reading the captures

Text output is in [`captures.txt`](captures.txt). The Wireshark files are attached to each GitHub Actions run (artifact `wan-lab`).

| Section | Look for |
|---|---|
| `mpls` | Requests carry two labels: the outer one is transport, the inner one is the customer VPN. Replies arrive with one, because the core router removes the outer label on the last hop |
| `esp-in-mpls` | ESP inside the MPLS labels. No data center address is visible to the provider |
| `vlan` | 802.1Q tags 10, 20 and 30 on one trunk |
| `nat-guest` | The guest segment leaves with its own uplink address |
| `pe1 vpnv4` | The two customer networks, exchanged between the provider's edge routers |

## What went wrong first

- The internet link was never up, because an interface named `b` was read as a command option. The failover test still passed, since business traffic was already on MPLS.
  The test now requires traffic to start on the internet link.
- The NAT test ran while spanning tree was still recovering from the test before it.
- iperf3 answered from the tunnel address instead of the data center address, so the QoS test had no data until the server was bound to one address.
