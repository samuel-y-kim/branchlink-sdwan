# 4. Preliminary design review (PDR)

> Sample record. Purpose: agree on the approach before the detail is built.

**Entry criteria:** discovery complete, SOW questions answered, HLD and capacity plan issued five working days earlier.

| # | Check | Evidence | Result |
|---|---|---|---|
| 1 | Every requirement maps to a design element | [HLD](../HLD.md), requirements table | Pass |
| 2 | Alternatives considered, with reasons | HLD, decisions | Pass |
| 3 | Each link carries a whole branch alone, after growth | [Capacity plan](03-capacity-plan.md) | Pass, 53% at worst |
| 4 | Routing scales to the agreed site count | Capacity plan, growth limits | **Failed first, then fixed:** BGP limit of 20 prefixes broke at the seventh branch |
| 5 | Single points of failure listed and accepted | HLD, limits | Open: R4 needs the sponsor |
| 6 | Security team agrees with segmentation and breakout | - | Open: R3 |
| 7 | Voice marking proven | - | Open: R2 |
| 8 | Operations can support it | [Troubleshooting guide](../troubleshooting.md), alerts | Pass |

**Decision (sample):** proceed to detailed design. R2 and R4 must close before the FDR.
