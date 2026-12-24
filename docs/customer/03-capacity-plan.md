# Capacity plan (generated, sample customer)

> Fictional customer. Demand figures are assumptions, not measurements. Written by `capacity.py`.

## Assumptions

- 20% of users on a call at peak, G.711 at 80 kbps, 107 kbps inside IPsec
- 300 kbps of business traffic per user at the busy hour, 6% IPsec overhead on 1,300-byte packets
- 30% growth over three years; a link is planned to at most 70%
- Each branch has 100 Mbps internet and 50 Mbps MPLS

## Branch links, after growth

Failover sizing: each link must carry the whole branch alone.

| Branch | Users today | Calls | Voice | Business | Total | Internet alone | MPLS alone |
|---|---|---|---|---|---|---|---|
| br1 | 60 | 16 | 1.7 Mbps | 24.7 Mbps | 26.4 Mbps | 26% | 53% |
| br2 | 40 | 11 | 1.2 Mbps | 16.5 Mbps | 17.6 Mbps | 18% | 35% |

Voice is guaranteed 2000 kbps before encryption, enough for 25 calls at once per branch.

## Hubs

One hub must carry everything if the other fails: **44 Mbps** of IPsec traffic, each way at peak. Check it against the vendor's IPsec figure for the exact model and
license, with the security features that will be on. A lab VM with one CPU is not sized for this.

## Growth limits in the design

| Limit | Value | Set by |
|---|---|---|
| Branches | 32 | Tunnel addressing: 64 /30s per transport, split over two hubs |
| Prefixes a branch learns at 32 branches | 98, limit 150 | `max_prefix.from_hub` |
| Prefixes a hub accepts per branch | 3, limit 10 | `max_prefix.from_branch` |
| Tunnels per hub at 32 branches | 64 | Check against the hub model |

Finding: the first version used one BGP prefix limit of 20 everywhere. From the seventh branch on, every branch would have learned more than
20 prefixes, and the sessions would have shut down. The limits are now separate and sized for 32 branches.
