# Failure simulation (generated)

Written by `simulate.py` from the rendered FortiGate configs. **This is a model, not a device test:** it shows where traffic
goes after the network settles, and says nothing about how long that takes.

## Every combination of failures

Parts that can fail: each hub, each hub's internet, MPLS and LAN port, and each branch's internet and MPLS link (12 parts).

| Parts failed together | Combinations | Both branches still reach the data center |
|---|---|---|
| 0 | 1 | 1 (100%) |
| 1 | 12 | 12 (100%) |
| 2 | 66 | 60 (91%) |
| 3 | 220 | 140 (64%) |

Broken expectations: **0**. Checked in every combination: traffic arrives whenever a working path exists, both directions
cross the same hub, guests never reach a company address, and company traffic never leaves through the internet.

Known limit: a working path means both ends reach the same hub. If branch 1 can only reach hub 1 and branch 2 only hub 2,
they cannot talk to each other, although both still reach the data center. That takes four failures at once.

## Where branch 1 traffic goes

| Failure | Business apps | Voice |
|---|---|---|
| None | Internet to hub 1 | MPLS to hub 1 |
| Branch 1 loses internet | MPLS to hub 1 | MPLS to hub 1 |
| Branch 1 loses MPLS | Internet to hub 1 | Internet to hub 1 |
| Hub 1 off | Internet to hub 2 | MPLS to hub 2 |
| Hub 2 off | Internet to hub 1 | MPLS to hub 1 |
| Hub 1 loses internet | MPLS to hub 1 | MPLS to hub 1 |
| Hub 1 loses MPLS | Internet to hub 1 | Internet to hub 1 |
| Hub 1 loses the data center LAN | Internet to hub 2 | MPLS to hub 2 |
| Hub 1 off + Branch 1 loses internet | MPLS to hub 2 | MPLS to hub 2 |
| Branch 1 loses internet + Branch 1 loses MPLS | Dropped: blackhole | Dropped: blackhole |
