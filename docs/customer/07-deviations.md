# 7. Design deviations and escalations

> Sample log.

**Rule:** the field team does not change the design on its own. If a site differs, they stop at the last good step and raise a deviation. The design authority
answers inside the change window: approve, approve with a time limit, or roll back.

| Level | Example | Who decides | Answer within |
|---|---|---|---|
| Minor | Different port, same function | Deployment lead, logged | At once |
| Major | Different address, provider or route policy | Design authority | 15 min in a window |
| Critical | A security control or the backup path is missing | Design authority and customer | Default is roll back |

| ID | Site | Deviation | Risk | Decision | Expires | Back to standard |
|---|---|---|---|---|---|---|
| D1 (sample) | br2 | MPLS circuit is late, go live on internet only | No backup path, voice has no preferred link | Approved with a limit | 14 days | Add MPLS, rerun T3 to T6 |
| D2 (sample) | br1 | Carrier hands off 1,400-byte MTU | Large packets dropped inside IPsec | Approved: lower tunnel MSS | Permanent, added to `sot.yml` | - |
| D3 (sample) | br2 | Request to turn off the hub's branch filter "for testing" | One branch could take over another's traffic | **Refused** | - | Test with a capture instead |
