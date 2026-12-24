#!/usr/bin/env bash
# Run the lab on the CallOps Proxmox host (pve01) from your laptop, through az run-command. No open ports needed.
#   bash scripts/lab.sh check|up|status|test|down      output is saved under evidence/
set -euo pipefail
cd "$(dirname "$0")/.."
MODE=${1:?usage: lab.sh check|up|status|test|down}
case $MODE in check|up|status|test|down) ;; *) echo "unknown mode: $MODE"; exit 2 ;; esac
RG=${BL_RG:-callops-rg-eastus}; VM=${BL_VM:-callops-pve01}
python3 render.py --check
state=$(az vm get-instance-view -g "$RG" -n "$VM" --query "instanceView.statuses[?starts_with(code,'PowerState')].code | [0]" -o tsv)
[ "$state" = PowerState/running ] || { echo "$VM is $state. Start it first (this costs money): az vm start -g $RG -n $VM"; exit 1; }
mkdir -p evidence; out=evidence/$MODE-$(date +%Y%m%d-%H%M%S).txt; tmp=$(mktemp); trap 'rm -f "$tmp"' EXIT
{ echo '#!/bin/bash'; echo 'mkdir -p /root/branchlink/repo && cd /root/branchlink/repo'
  echo "echo $(tar -czf - build lab | base64 -w0) | base64 -d | tar -xz"
  echo "bash lab/host.sh $MODE > /root/branchlink/$MODE.log 2>&1; rc=\$?; tail -c 3800 /root/branchlink/$MODE.log; echo; echo \"exit code \$rc\""; } > "$tmp"
az vm run-command invoke -g "$RG" -n "$VM" --command-id RunShellScript --scripts @"$tmp" --query "value[0].message" -o tsv | tee "$out"
echo "Saved: $out"; grep -q '^exit code 0' "$out"
