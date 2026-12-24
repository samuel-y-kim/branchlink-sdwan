# Routing lab results

2026-12-24, GitHub Actions, FRR 8.4.4, commit `037cd03`. **11 of 11 passed.** Repeated on every push (job `routing-lab`).

Real BGP and OSPF, with policy converted from the FortiGate configs. No FortiGate, IPsec or SD-WAN probes are involved.

| # | Test | Result |
|---|---|---|
| R1 | All BGP sessions up and routes settled | 8 of 8 |
| R2 | Branch keeps every path to the data center | 4 paths installed |
| R3 | Core sends replies through hub 1 | yes |
| R4 | Branch 1 reaches branch 2 | yes |
| R5 | Hub refuses a route the branch does not own | offered, not installed |
| R6 | Tagged routes do not loop from OSPF into BGP | no loop |
| R7 | The link carrying the traffic goes down | no lost replies at 20 pings/s |
| R8 | Hub 1 goes silent, no link-down signal | 14.7 s without replies, then hub 2 |
| R9 | Hub 1 returns and is preferred again | yes |
| R10 | All links down | 0 packets left on the internet port |
| R11 | Everything recovers | 8 of 8 sessions |

R8 took 10.2 to 14.7 s over four runs. That matches the timers (OSPF dead 12 s, BGP hold 15 s) and is the target in the HLD.
R7 is fast because Linux signals a cut link at once. A FortiGate tunnel has to detect the loss first, by design after about 2.5 s.

## What the first runs got wrong

- R5 failed three times. The branch never sent the bad route, because FRR does not re-announce by itself after an outbound filter changes.
  The hub's filter had not been tested until `clear bgp ... soft out` was added.
- R7 first passed by cutting a link that carried no traffic. It now finds the busy link and cuts that one.
