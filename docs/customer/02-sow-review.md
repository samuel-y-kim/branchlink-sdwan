# 2. Statement of work review

> Fictional SOW. The point is the method: compare what was sold with what the design needs, before any design work.

| SOW line (sample) | Clear? | Finding | Action |
|---|---|---|---|
| "Deploy SD-WAN at 2 branches and 1 hub" | No | One hub cannot meet the outage target from discovery | Change request: second hub |
| "Integrate with existing data center network" | No | Protocol, handoff and owner not named | Agree: OSPF area 0, customer owns the core |
| "Segment guest traffic" | Yes | Guest VRF with its own uplink | Uplink cost belongs to the customer: confirm |
| "Provide high availability" | No | HA of what? Links, hubs or devices? | Define per part. Branch device HA is **not** included |
| "Migrate with minimal downtime" | No | Not measurable | Replace with: 60-minute window per branch, rollback at 45 minutes |
| "Quality of service for voice" | Partly | No limit given | Use 100 ms, 30 ms jitter, 2% loss |
| Circuits | Missing | Who orders them, and by when? | Customer orders. Cutover date depends on it |
| Licenses and support term | Missing | Needed for updates and encryption | Add to the bill of materials |
| Acceptance criteria | Missing | Without them there is no end | Attach the [test plan](../test-plan.md) |

**Result:** design may start. Two lines need a change request (second hub, license term), and the customer must approve the measurable wording.
