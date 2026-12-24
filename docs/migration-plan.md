# Migration plan: from 2 branches to 25

> Sample plan for the fictional customer in [`customer/`](customer/README.md), who expects up to 25 branches in three years. It has not been carried out.
> [MOP-001](MOP-001-branch-cutover.md) covers the change at one branch. This page covers the order, the overlap and when to stop.

## The hard part: two networks at once

For months, some branches are on the new WAN and some on the old one. Both must reach the data center **and each other**.

```text
new branch - hub - data center core - old WAN - old branch
```

The first design did not allow this. The hubs passed only the data center networks to the branches, so a moved branch had no route to a branch that was still waiting.
The fix is one list in [`sot.yml`](../sot.yml):

```yaml
legacy: [10.50.23.0/24, 10.50.123.0/24]    # sites still on the old WAN
```

| Moment | Change |
|---|---|
| Before wave 0 | List the networks of every old branch |
| A branch moves | In one commit: remove its networks from `legacy`, add its line under `branches` |
| Forgotten | `render.py` stops with an error if a moved branch is still on the list |
| After the last wave | The list is empty, and the old WAN has nothing left to carry |

[`tests/test_migration.py`](../tests/test_migration.py) checks this on the rendered configs: the gap without the list, traffic both ways with it, and again with a hub, a link or a hub's LAN
down. The same file renders all **32 branches** the design allows and checks that every one reaches the data center and branch 1, also with hub 1 off. This is a simulation, not a device test.

**Must be agreed with the customer first:** the old WAN has to learn the new branches from the core, and stop announcing a branch once it has moved.

## Waves

| Wave | Branches | Total | Chosen because | Watch before the next wave |
|---|---|---|---|---|
| 0 | Hubs only | 0 | No users affected | 1 week, old WAN untouched |
| 1 | 2 pilots | 2 | One small and one typical, IT staff nearby, both circuits delivered | 2 weeks, including a month end |
| 2 | 4 | 6 | Easy sites | 1 week |
| 3 | 8 | 14 | Mixed | 1 week |
| 4 | 11 | 25 | Largest and hardest last, when the team is quickest | 2 weeks, then close the old WAN |

One team moves one branch per 60-minute window. No more than two branches on one night, so a rollback never competes with a cutover.

## Go or no-go, before every wave

| Check | Go |
|---|---|
| Both circuits delivered and tested at each site | All, or a [deviation](customer/07-deviations.md) approved |
| Configs rendered from the approved commit, all checks passing | Yes |
| Alerts since the last wave | None open, every one explained |
| Rollbacks in the last wave | None, or the cause is fixed and tested |
| Hub load, projected with this wave added | Below 70% ([capacity plan](customer/03-capacity-plan.md)) |
| Someone on site, and the old router still in place | Yes |

One "no" moves the site to a later wave, not the whole wave.

## Stop rules

- **Stop the night:** one rollback. Find the cause before the second site.
- **Stop the program:** two rollbacks with the same cause, or any problem that reaches a branch that was not being changed.
- **Go back:** each branch can return on its own for seven days, because its old router stays in place and its networks go back on the `legacy` list.

## Main risks

| Risk | Sign | Response |
|---|---|---|
| Circuits arrive late | No delivery date four weeks before | Swap the site to a later wave |
| A branch is announced by both WANs | Two paths at the core for one network | Old WAN filters it in the same window, step 5 of the MOP |
| The hub runs out of capacity as sites join | Hub load above 70% | Pause before wave 4, resize the hub |
| Users blame every problem on the new WAN | Tickets rise after a cutover | Measure each site for a week before it moves, then compare |
