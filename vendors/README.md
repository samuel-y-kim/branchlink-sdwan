# The same design on other platforms

**Status: design translation only.** The project was built for Fortinet. Nothing here has run on Cisco or Juniper equipment, and it is not hands-on experience with them.

| BranchLink intent | Fortinet Secure SD-WAN | Cisco Catalyst SD-WAN (Viptela) | Juniper Session Smart Routing |
|---|---|---|---|
| Central control | `sot.yml`, or FortiManager | SD-WAN Manager and Controller | Conductor |
| Overlay | IPsec tunnels, one per link | IPsec between TLOCs, set up through OMP | Tunnel-free: session metadata between routers (SVR) |
| Overlay routing | BGP per tunnel | OMP | Service and tenant model, with BGP at the edges |
| Link names | SD-WAN members | Colors: `biz-internet`, `mpls` | Neighborhoods and vectors |
| Link quality | Health check with ping | BFD on every tunnel | BFD between peers |
| Voice prefers MPLS inside the SLA | Rule, `mode sla`, member order | App-route policy, preferred color | Service policy with vector priority |
| Hub 1 before hub 2 | One rule set per hub, OSPF metric | Control policy, route preference | Service route order |
| Guest isolation | VRF 30 | Separate service VPN | Separate tenant |
| Branch may only announce its own networks | Route map on the hub | Control policy, or OMP advertise settings | Tenant and service definitions |
| Data center handoff | OSPF to BGP, tagged | OSPF to OMP in the service VPN | OSPF or BGP on the router |

`cisco-policy.txt` is the Cisco policy rendered from the same `sot.yml`.

![The BranchLink sites as Cisco WAN Edge routers, with colors, service VPNs and controllers](../docs/topology-cisco.png)

## Next: a Cisco DevNet sandbox

1. Connect to the sandbox VPN, then read what is there. This sends no configuration and saves `evidence/cisco-sandbox.json`:

   ```bash
   python3 vendors/sandbox.py https://MANAGER --user NAME --insecure
   ```

2. Map the BranchLink site IDs (1, 2, 101-132) and VPN 10 to the ones in the sandbox.
3. Load the policy, record what the controller accepts or rejects, and update the status above.

`sandbox.py` has been tested against a stand-in, not a real Manager.
