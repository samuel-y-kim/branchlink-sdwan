# 5. Final design review (FDR)

> Sample record, filled in with the project's true state. **Result: not approved for deployment.**

**Entry criteria:** LLD, configs, test results and MOP issued. All PDR actions closed or accepted in writing.

| # | Check | Evidence | Result |
|---|---|---|---|
| 1 | LLD and configs come from the approved source | `render.py --check` in CI | Pass |
| 2 | Configs are consistent | Automated checks in CI | Pass |
| 3 | Failure paths analyzed | [Simulation](../simulation.md): 299 states, 0 broken rules | Pass |
| 4 | Routing policy proven on running routers | [Routing lab](../routing-lab-results.md): 11 of 11 | Pass, on FRR |
| 5 | Transport, encryption, segmentation, firewall policy, QoS and steering proven | [WAN lab](../wan-lab-results.md) | Pass, on Linux and FRR |
| 6 | Acceptance tests T1 to T15 on the real product | [Test plan](../test-plan.md) | **Not run: licenses pending** |
| 7 | Cutover and rollback rehearsed | [MOP-001](../MOP-001-branch-cutover.md) | **Not rehearsed** |
| 8 | Alerts fire and clear | [WAN lab](../wan-lab-results.md) W19 to W23, then test T14 on the product | Pass in the lab. **T14 not run** |
| 9 | PDR risks closed | R1 to R4 | **Open** |
| 10 | Old and new sites can talk during the rollout | [Migration plan](../migration-plan.md) | **Failed first, then fixed** in the design. Pass in simulation |

**Decision (sample):** hold. Checks 6 to 9 must pass, because the labs prove the design and not the FortiGate configs.
