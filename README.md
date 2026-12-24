# BranchLink SD-WAN

[![ci](https://github.com/samuel-y-kim/branchlink-sdwan/actions/workflows/ci.yml/badge.svg)](https://github.com/samuel-y-kim/branchlink-sdwan/actions/workflows/ci.yml)

A hub-and-branch enterprise WAN design on FortiGate SD-WAN: two transports per site, application-aware path
selection, BGP and OSPF route policy, QoS, VLAN and VRF segmentation, NAT, WAN monitoring, and a cutover plan with rollback. Every device config is rendered from one file,
[`sot.yml`](sot.yml).

It follows the method of [callops-lab](https://github.com/samuel-y-kim/callops-lab) (one source of truth, tests in CI,
evidence per requirement). callops-lab covers the data center and clouds; this project covers the WAN between sites.

**Status: designed and checked offline. Not yet run on FortiGates.** Phase 2 deploys it; until then nothing here is a
FortiGate result. What has been tested: the BGP and OSPF policy on real FRR routers (`docs/routing-lab-results.md`), and failover paths in a
simulation of the configs (`docs/simulation.md`).

```mermaid
flowchart LR
  DC["DC core<br/>OSPF area 0"] --- HUB["hub 1 (preferred)<br/>AS 65210"]
  DC --- HUB2["hub 2 (standby)<br/>AS 65210"]
  HUB2 <-.->|"inet + mpls"| BR1
  HUB2 <-.->|"inet + mpls"| BR2
  HUB <-->|"inet: IPsec + eBGP"| BR1["br1<br/>AS 65211"]
  HUB <-->|"mpls (simulated): IPsec + eBGP"| BR1
  HUB <-->|"inet: IPsec + eBGP"| BR2["br2<br/>AS 65212"]
  HUB <-->|"mpls (simulated): IPsec + eBGP"| BR2
```

## Use

```bash
pip install -r requirements.txt
python3 render.py          # sot.yml -> build/*.conf, monitoring/*.yml, docs/LLD.md
python3 simulate.py        # break it in every combination -> docs/simulation.md
sudo bash frrlab/lab.sh    # real BGP and OSPF on FRR (Linux, root) -> evidence/frr-lab.md
pytest -q                  # all checks
```

To add a branch, add one line under `branches:` in `sot.yml` and render again. Both hubs get their tunnels, BGP peers, SLA
probes, rules and route policy automatically.

## Contents

| File | What it is |
|---|---|
| `docs/HLD.md` | High-level design: requirements, decisions and reasons |
| `docs/LLD.md` | Low-level design tables, generated |
| `docs/test-plan.md` | Acceptance tests with pass criteria |
| `docs/MOP-001-branch-cutover.md` | Cutover of one branch, with a rollback per step |
| `simulate.py`, `docs/simulation.md` | Failure simulation: every combination of up to three failures, from the real configs |
| `frrlab/` | Free routing lab: the BGP and OSPF policy from the configs on real FRR routers, with measured failover |
| `docs/phase-2.md` | How to run it on Proxmox, and what is needed first |
| `lab/`, `scripts/lab.sh` | Deployment and automated acceptance tests |
| `build/` | Rendered FortiGate configs; pre-shared keys are placeholders |
| `monitoring/` | Prometheus targets and alerts (rendered), SNMP exporter input |
| `tests/` | Offline checks: addressing, mirrored tunnels, references, route leaks, failover coverage, guest isolation, NAT scope |

## Phases

| Phase | Scope | Status |
|---|---|---|
| 1 | Design, templates, offline tests, MOP, test plan | done |
| 1b | VLANs, VRFs, NAT, WAN monitoring, second hub | done (design) |
| 1c | Failure simulation, free routing lab on FRR | done: 0 problems in 299 states, 11 of 11 lab tests ([results](docs/routing-lab-results.md)) |
| 2 | Three FortiGate-VMs, transports and test hosts on the CallOps Proxmox host (`docs/phase-2.md`) | code written, not run |
| 3 | Run the test plan, save evidence, fix what the devices reject | open |
| 4 | Troubleshooting guide (`docs/troubleshooting.md`) | written; captures and real faults open |
