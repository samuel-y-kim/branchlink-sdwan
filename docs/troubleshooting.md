# Troubleshooting guide

Work from the bottom up: link, tunnel, route, SD-WAN rule, firewall policy. Written from the design; sample captures are in [`captures.txt`](captures.txt), and phase 4 adds FortiGate faults.

## First five commands

```text
get vpn ipsec tunnel summary                 # tunnels up?
diagnose sys sdwan health-check              # loss, latency, jitter per link
get router info bgp summary                  # sessions, prefixes received
get router info routing-table all            # what is installed
diagnose sys sdwan service4                  # which link each rule picked, and why
```

## By symptom

| Symptom | Check | Likely cause |
|---|---|---|
| Tunnel down, peer answers ping | `diagnose vpn ike log filter rem-addr4 <peer>` (older releases: `dst-addr4`), then `diagnose debug application ike -1` | Key or proposal mismatch; wrong `remote-gw` |
| Tunnel up, BGP stuck in Active or Connect | `execute ping-options source <tunnel IP>`, then ping the peer | Wrong tunnel address or `remote-as` |
| BGP up, route missing | `get router info bgp neighbors <peer> received-routes`, then the route map | The prefix is not in `FROM-*`, or the sender's `TO-*` drops it |
| Only one of two paths installed | `get router info routing-table details <prefix>` | `ebgp-multipath` off, or unequal attributes. SD-WAN cannot use the missing path |
| Voice on the wrong link | `diagnose sys sdwan service4`; sniff for ToS `0xb8` | Phone not marking EF, or the preferred link is out of SLA |
| Link is fine, probe says dead | Policy `sla-probes`; ping the far loopback from the tunnel address | Policy missing, or an admin trusted-host list is blocking ping |
| Ping works, sessions hang | `diagnose sniffer packet any 'host <x>' 4` on both hubs | Replies return through the other hub: compare the OSPF metric with the branch rule order |
| Large transfers stall, small ones work | Ping with DF set, growing sizes | MTU or MSS inside IPsec |
| Company traffic dropped when the WAN is down | `get router info routing-table details <prefix>` | Working as designed: the blackhole route |
| Guest cannot browse | Uplink gateway; `diagnose sniffer packet port4` | VRF 30 default route or uplink |

## Follow one flow through the firewall

```text
diagnose debug flow filter addr <host>
diagnose debug flow trace start 20
diagnose debug enable
...
diagnose debug disable
diagnose debug reset
```

Always finish with the last two commands. Debugging left on loads the CPU.
