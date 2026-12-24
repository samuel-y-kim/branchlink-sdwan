# BranchLink SD-WAN

[![ci](https://github.com/samuel-y-kim/branchlink-sdwan/actions/workflows/ci.yml/badge.svg)](https://github.com/samuel-y-kim/branchlink-sdwan/actions/workflows/ci.yml)

A hub-and-branch enterprise WAN design on FortiGate SD-WAN: two transports per site, application-aware path
selection, BGP and OSPF route policy, QoS, VLAN and VRF segmentation, NAT, WAN monitoring, and a cutover plan with rollback. Every device config is rendered from one file,
[`sot.yml`](sot.yml).

It follows the method of [callops-lab](https://github.com/samuel-y-kim/callops-lab) (one source of truth, tests in CI,
evidence per requirement). callops-lab covers the data center and clouds; this project covers the WAN between sites.

**Status: designed, simulated and tested on Linux and FRR. Not yet run on FortiGates.** Nothing here is a FortiGate, Cisco or Juniper result.

![Topology: data center core, two hubs, internet and MPLS provider, two branches with three VLANs each](docs/topology.png)

## What is proven, and how

| Skill | Evidence | Result |
|---|---|---|
| BGP and OSPF policy, failover | [Routing lab](docs/routing-lab-results.md), real FRR routers | 11 of 11. Hub failover in 10 to 15 s |
| MPLS L3VPN, IPsec, VLANs, spanning tree, VRF, NAT, QoS | [WAN lab](docs/wan-lab-results.md), with [packet captures](docs/captures.txt) | 23 of 23. Voice lost 0% on an overloaded link |
| Firewall policy | WAN lab, rules converted from the FortiGate config | Unwanted connections open before, blocked after |
| Application-aware path selection | WAN lab, with a small steering program | Business traffic leaves a dead link in about 1 s |
| Resiliency design | [Failure simulation](docs/simulation.md) of the rendered configs | 299 failure states, 0 broken rules |
| Multi-site migration | [Migration plan](docs/migration-plan.md), simulated with old and new sites mixed | Works at 32 branches, also with hub 1 off |
| Observability | [Alert rules](monitoring/alerts.yml), run by Prometheus in the WAN lab | The right alert fires for loss, a dead tunnel and a lost site |
| Automation | [One source file](sot.yml) renders every config, alert and design table | 78 offline checks |
| AI | [What-if tool](assistant/README.md) that answers from the simulator, read only | Tested with the official MCP client |
| Design process | [HLD](docs/HLD.md), [LLD](docs/LLD.md), [cutover](docs/MOP-001-branch-cutover.md), [reviews and handover](docs/customer/README.md) | Written for a fictional customer |
| Cisco and Juniper SD-WAN | [Design translation](vendors/README.md) | On paper only. Cisco sandbox is next |

**Mistakes the tests caught:** a BGP limit that would have cut off every branch at the seventh site, a rollout where moved and unmoved branches could not talk, and a failover
test that passed while the link was never up. Each is written up where it was found.

## Use

```bash
pip install -r requirements.txt
python3 render.py          # sot.yml -> build/*.conf, monitoring/*.yml, docs/LLD.md
python3 simulate.py        # break it in every combination -> docs/simulation.md
sudo bash frrlab/lab.sh    # real BGP and OSPF on FRR (Linux, root) -> evidence/frr-lab.md
sudo bash frrlab/wan.sh    # MPLS, IPsec, switching, firewall, QoS, alerts -> evidence/wan-lab.md
pytest -q                  # all checks
```

To add a branch, add one line under `branches:` in `sot.yml` and render again. Both hubs get their tunnels, BGP peers, SLA
probes, rules and route policy automatically.

## Contents

| File | What it is |
|---|---|
| `docs/BranchLink_SD-WAN.pptx` | Slides |
| `docs/HLD.md` | High-level design: requirements, decisions and reasons |
| `docs/LLD.md` | Low-level design tables, generated |
| `docs/test-plan.md` | Acceptance tests with pass criteria |
| `docs/MOP-001-branch-cutover.md` | Cutover of one branch, with a rollback per step |
| `docs/migration-plan.md` | Moving 25 branches in waves, with old and new sites running side by side |
| `assistant/` | Lets an AI assistant ask the simulator "what if" questions |
| `simulate.py`, `docs/simulation.md` | Failure simulation: every combination of up to three failures, from the real configs |
| `docs/customer/` | Discovery, SOW review, capacity plan, PDR, FDR, sign-off, handover and deviations, for a **fictional** customer |
| `docs/captures.txt` | Packet captures from the WAN lab: MPLS labels, ESP, VLAN tags, NAT |
| `vendors/` | The same design translated to Cisco Catalyst SD-WAN ([topology](docs/topology-cisco.png)) and Juniper SSR. On paper only |
| `vendors/sandbox.py` | Reads site IDs, OMP and BFD state from a Cisco SD-WAN Manager. Tested against a stand-in only |
| `frrlab/wan.sh` | WAN lab: MPLS VPN, IPsec, switching, NAT, firewall, QoS, link steering, live alerts |
| `frrlab/` | Free routing lab: the BGP and OSPF policy from the configs on real FRR routers, with measured failover |
| `docs/phase-2.md` | How to run it on Proxmox, and what is needed first |
| `lab/`, `scripts/lab.sh` | Deployment and automated acceptance tests |
| `build/` | Rendered FortiGate configs; pre-shared keys are placeholders |
| `monitoring/` | Prometheus targets and alerts (rendered), alert tests, SNMP exporter input |
| `tests/` | Offline checks: addressing, mirrored tunnels, references, route leaks, failover coverage, guest isolation, NAT scope |

## Phases

| Phase | Scope | Status |
|---|---|---|
| 1 | Design, templates, offline tests, MOP, test plan | done |
| 1b | VLANs, VRFs, NAT, WAN monitoring, second hub | done (design) |
| 1c | Failure simulation, free routing lab on FRR | done: 0 problems in 299 states, 11 of 11 lab tests ([results](docs/routing-lab-results.md)) |
| 1d | WAN lab, customer documents, vendor translations | done |
| 1e | Load the Cisco policy on a DevNet Catalyst SD-WAN sandbox and save the evidence | next: reader script written, nothing loaded yet |
| 1f | Firewall and live alert tests, multi-site migration, what-if tool | done, on Linux and in simulation |
| 2 | Three FortiGate-VMs, transports and test hosts on the CallOps Proxmox host (`docs/phase-2.md`) | code written, not run |
| 3 | Run the test plan, save evidence, fix what the devices reject | open |
| 4 | Troubleshooting guide (`docs/troubleshooting.md`) | written; captures and real faults open |
