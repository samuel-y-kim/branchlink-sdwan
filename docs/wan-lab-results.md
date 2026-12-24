# WAN lab results

2026-12-24, GitHub Actions, commit `6cbb73f`. **15 of 15 passed.** Repeated on every push (job `wan-lab`).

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
| W9 | Spanning tree blocks the spare uplink, then uses it | 1 port blocked, 7.9 s to recover |
| W10 | Guest VRF reaches only the internet | 0 of 4 company addresses, internet yes |
| W11 | NAT hides inside addresses, each segment on its own uplink | company 3, guest 3, untranslated 0 |
| W12 | 20% loss on MPLS: voice moves while the tunnel is still up | 2.1 s |
| W13 | Voice returns to MPLS after recovery | 8.7 s |
| W14 | Internet link silently dead: business traffic moves to MPLS | was on inet, 1.1 s without replies (target about 2.5 s) |
| W15 | QoS protects voice on an overloaded link | voice lost 0%, bulk lost 67.1% |

## Notes

- **W12** depends on chance, because the loss is random: 1.1, 9.2 and 2.1 s over three runs.
- **W14** beats the 2.5 s design target because the lab judges loss over 20 probes, so one lost probe already breaks the 2% limit. A FortiGate has its own
  averaging and must be measured separately.
- **W15** offered 30 Mbit/s of bulk traffic to a 10 Mbit/s port. Bulk loss was 87% and 67% in two runs. Voice lost nothing in both.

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
