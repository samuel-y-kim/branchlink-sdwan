# BranchLink SD-WAN

A hub-and-branch enterprise WAN design on FortiGate SD-WAN: two transports per site, application-aware path
selection, BGP and OSPF route policy, QoS, and a cutover plan with rollback. Every device config is rendered from one file,
[`sot.yml`](sot.yml).

It follows the method of [callops-lab](https://github.com/samuel-y-kim/callops-lab) (one source of truth, tests in CI,
evidence per requirement). callops-lab covers the data center and clouds; this project covers the WAN between sites.

**Status: designed and checked offline. Not yet run on FortiGates.** Phase 2 deploys it; until then nothing here is a
measured result.

```mermaid
flowchart LR
  DC["DC core<br/>OSPF area 0"] --- HUB["hub<br/>AS 65210"]
  HUB <-->|"inet: IPsec + eBGP"| BR1["br1<br/>AS 65211"]
  HUB <-->|"mpls (simulated): IPsec + eBGP"| BR1
  HUB <-->|"inet: IPsec + eBGP"| BR2["br2<br/>AS 65212"]
  HUB <-->|"mpls (simulated): IPsec + eBGP"| BR2
```

## Use

```bash
pip install -r requirements.txt
python3 render.py          # sot.yml -> build/*.conf and docs/LLD.md
pytest -q                  # design checks
```

To add a branch, add one line under `branches:` in `sot.yml` and render again. The hub gets its tunnels, BGP peers, SLA
probes, rules and route policy automatically.

## Contents

| File | What it is |
|---|---|
| `docs/HLD.md` | High-level design: requirements, decisions and reasons |
| `docs/LLD.md` | Low-level design tables, generated |
| `docs/test-plan.md` | Acceptance tests with pass criteria |
| `docs/MOP-001-branch-cutover.md` | Cutover of one branch, with a rollback per step |
| `build/` | Rendered FortiGate configs; pre-shared keys are placeholders |
| `tests/` | Offline checks: addressing, mirrored tunnels, references, route leaks, failover coverage |

## Phases

| Phase | Scope | Status |
|---|---|---|
| 1 | Design, templates, offline tests, MOP, test plan | done |
| 2 | Terraform: 3 FortiGate-VMs in Azure, two transport subnets, test hosts | next |
| 3 | Run the test plan, save evidence, fix what the devices reject | open |
| 4 | Packet captures and a troubleshooting guide from real faults | open |
