# Phase 2: run the design on Proxmox

Status: written and dry-run tested with stand-ins for the Proxmox commands. Not yet run on the host.

## What you need first

| Item | Where it goes on pve01 |
|---|---|
| FortiGate-VM KVM image (`fortios.qcow2` from the *new deployment* zip, 7.6) | `/root/branchlink/fortios.qcow2` |
| Three VM licenses with full encryption | `/root/branchlink/lic/hub.lic`, `br1.lic`, `br2.lic` |
| Optional fourth license, for the second hub | `/root/branchlink/lic/hub2.lic` |

**The free permanent trial does not work here.** Fortinet limits it to low encryption, one copy per account, and three interfaces, three
policies and three routes per device ([source](https://docs.fortinet.com/document/fortigate/7.4.6/administration-guide/441460)).
This design uses AES-256, four ports and up to eight policies. Ask Fortinet or a partner for evaluation licenses.

If no licenses are available, pay-as-you-go FortiGates in Azure are only a partial substitute. Azure virtual networks do not carry VLAN tags or
multicast, so the VLANs, VRRP and the OSPF session to the core could not run as designed. Tunnels, BGP and SD-WAN failover could.

## Run

```bash
bash scripts/lab.sh check    # changes nothing; lists what is missing
bash scripts/lab.sh up       # bridges, test hosts, three FortiGates (four with hub2.lic)
bash scripts/lab.sh test     # acceptance tests, saved to evidence/
bash scripts/lab.sh down     # removes everything the lab created
```

pve01 bills while it runs. Bridges and test hosts do not survive a host reboot; run `up` again and it rebuilds what is missing.

## Safety

- Only VMs tagged `branchlink` are ever stopped or deleted. If IDs 610-613 are taken, the run stops.
- The lab networks cannot reach private ranges, so they cannot touch CallOps or the Azure VNet.
- Secrets are generated on the host in `/root/branchlink/secrets` (root only) and are never printed.
- Every fault the tests inject is undone, even if the run is interrupted.

## Manual tests

- **T9, QoS:** limit the br1 internet port on the host (`tc qdisc add dev tap611i0 root tbf rate 20mbit burst 32k latency 50ms`), set the FortiGate's
  outbound bandwidth to match, fill the link with `iperf3`, and send EF-marked UDP next to it.
- **T14, alerts:** point Prometheus and snmp_exporter at the loopbacks, shut one tunnel, and watch the alert fire and clear.
