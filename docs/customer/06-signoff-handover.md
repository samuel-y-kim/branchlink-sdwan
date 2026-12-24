# 6. Customer sign-off and handover to deployment

> Sample form. Not signed, because the FDR is on hold.

## Technical sign-off

By signing, the customer accepts the design, its listed limits and the acceptance tests. It is not acceptance of the installed network.

| Item | Version | Accepted |
|---|---|---|
| High-level and low-level design | | ☐ |
| Capacity plan and its assumptions | | ☐ |
| Limits: one data center, one device per branch | | ☐ |
| Acceptance tests and pass criteria | | ☐ |
| Cutover window, rollback rule, contacts | | ☐ |

| Role | Name | Date | Signature |
|---|---|---|---|
| Customer IT lead | | | |
| Customer security | | | |
| Design authority | | | |

## Handover pack for the deployment team

| Must include | Where | Ready |
|---|---|---|
| Configs per device, and how to rebuild them | `build/`, `render.py` | ☑ |
| Addressing, tunnels, rules, route policy | [LLD](../LLD.md) | ☑ |
| Step-by-step change with checks and rollback | [MOP-001](../MOP-001-branch-cutover.md) | ☑ |
| Acceptance tests with expected results | [Test plan](../test-plan.md) | ☑ |
| Secrets, through the password vault and never by email | Vault reference | ☐ |
| Circuit IDs, carrier contacts, site contacts, access hours | Customer | ☐ |
| Known limits and open risks | [HLD](../HLD.md), discovery risks | ☑ |
| Who to call for a design question during the change | Design authority | ☐ |

**Handover meeting (45 min):** the deployment lead explains the change back to the designer, step by step. Anything unclear is fixed in the documents, not
answered in chat. Handover is complete when the deployment lead accepts the pack in writing.
