# MOP-001: Move one branch to SD-WAN

| Field | Value |
|---|---|
| Scope | One branch; the hub is already in service |
| Window | 60 min, 15 min of it reserved for rollback |
| Impact | Branch WAN interruption while the default path moves (step 5) |
| Go / no-go | Change lead, network design, customer contact |

## Pre-checks

- [ ] Current config backed up from both hubs and the branch router; restore file opened and checked
- [ ] `render.py --check` and tests pass on the approved commit
- [ ] Out-of-band access to the branch confirmed
- [ ] Baseline saved: routes, ping times and application checks from three hosts

## Steps

| # | Action | Check | Rollback |
|---|---|---|---|
| 1 | Load the branch's tunnels, peers and probes on hub 2, check, then on hub 1 | Existing branches' BGP sessions unchanged after each hub | Restore that hub's backup |
| 2 | Load the branch config with the LAN port down | Device reachable out of band | Power off; no traffic is on it |
| 3 | Bring up all four tunnels | 4 of 4 up, SLA in range for 5 min | Shut the tunnels |
| 4 | Check BGP and route policy | Branch receives the DC and site networks; hub receives only the branch's corp, voice and loopback | Shut the BGP neighbors |
| 5 | Move the corp, voice and guest gateways to the FortiGate | Corp and voice reach the DC and the other branch; guest reaches only the internet | Move the gateway back to the old router |
| 6 | Run T3 and T5 for this branch | Pass criteria met | As step 5 |
| 7 | Customer application check and sign-off | Signed | As step 5 |

**Stop rule:** if step 5 or 6 is not passing 45 minutes into the window, roll back.

## After

Keep the old router powered and cabled for 7 days. Send the post-change report and hand over to operations.
