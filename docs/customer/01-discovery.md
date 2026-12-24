# 1. Discovery and design workshop

> Fictional customer. Answers are sample data.

## Before the workshop

Ask for: current network diagram, device list with versions, circuit contracts with end dates, IP plan, last 12 months of WAN incidents, application list with owners.

## Workshop agenda (3 hours)

| Time | Topic | Who must be there |
|---|---|---|
| 0:00 | Goals, and what "success" means | Sponsor, IT lead |
| 0:20 | Sites, circuits, contracts | Network, procurement |
| 0:50 | Applications and what an outage costs | Application owners |
| 1:20 | Routing, addressing, data center handoff | Network |
| 1:50 | Security, guest access, logging, compliance | Security |
| 2:20 | Failure scenarios: walk through each one | All |
| 2:45 | Risks, open questions, owners and dates | All |

## Questions and sample answers

| Area | Question | Sample answer | Effect on the design |
|---|---|---|---|
| Business | What must keep working when a link fails? | Phones and order entry | Voice and business classes, two links per site |
| Business | How long an outage is acceptable? | "Seconds for a link, under a minute for the data center router" | SLA probes, second hub |
| Sites | How many now, how many in three years? | 2 branches now, up to 25 | Addressing for 32 branches |
| Transport | Which circuits, and are the paths really separate? | Internet and MPLS, **same building entry, not confirmed** | Risk R1 |
| Routing | What runs in the data center? | OSPF area 0 | OSPF to BGP at the hubs, tagged |
| Addressing | Any overlaps, or address space nobody owns? | Guest range is reused at every site | Guest in its own VRF, never advertised |
| Security | May branches go straight to the internet? | Yes for web and DNS, logged | Local breakout with NAT, deny the rest |
| Security | Who may reach what between sites? | **No matrix exists** | Risk R3 |
| Voice | Do phones mark their traffic? | "We think so" | Check with a capture. Risk R2 |
| Capacity | Users, calls at peak, busiest hour? | 60 and 40 users, 1 in 5 on a call | Capacity plan |
| Operations | Who watches it, and who is called at night? | Global operations, 24x7 | Alerts with a first action |
| Change | When may we cut over? | Saturday, 60 minutes | MOP-001 |

## Risks raised

| ID | Risk | Owner | Closed by |
|---|---|---|---|
| R1 | Both circuits may share one cable path, so one cut takes both | Customer, carrier | Written path confirmation before FDR |
| R2 | Phones may not mark voice, so it would be treated as business traffic | Customer voice team | Packet capture at one branch before PDR |
| R3 | No access matrix between sites, so the first policy is wide open | Customer security | Matrix before the second branch |
| R4 | Both hubs are in one data center | Customer sponsor | Accepted in writing, or a second site is funded |
