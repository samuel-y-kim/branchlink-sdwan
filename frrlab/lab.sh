#!/usr/bin/env bash
# Routing lab: the BGP and OSPF policy from the FortiGate configs, running on FRR in network namespaces.
#   sudo bash frrlab/lab.sh            build, test, write evidence/frr-lab.md, clean up
#   sudo bash frrlab/lab.sh keep       same, but leave it running (look around: ip netns exec bl-br1 vtysh -N bl-br1)
#   sudo bash frrlab/lab.sh down       clean up
# Needs Linux with root: GitHub Actions, or Ubuntu in WSL 2.
#   sudo apt-get install -y frr iproute2 iputils-ping iptables python3-yaml python3-jinja2
set -uo pipefail
cd "$(dirname "$0")/.."
ROUTERS=(core hub hub2 br1 br2); FRR=/usr/lib/frr; W=/run/branchlink; OUT=evidence/frr-lab.md
CORE=172.16.10.1; H1=10.50.21.10; H2=10.50.22.10
n() { local x=$1; shift; ip netns exec "bl-$x" "$@"; }
v() { local x=$1; shift; vtysh -N "bl-$x" "$@" 2>/dev/null; }
die() { echo "STOP: $*" >&2; exit 1; }

down() {
  local x p; for x in $(ip netns list 2>/dev/null | awk '/^bl-/{print $1}'); do
    for p in $(ip netns pids "$x"); do kill "$p" 2>/dev/null; done; done
  sleep 1; for x in $(ip netns list 2>/dev/null | awk '/^bl-/{print $1}'); do ip netns del "$x"; rm -rf "/etc/frr/$x" "/var/run/frr/$x"; done; rm -rf "$W"
}

build() {
  [ "$(id -u)" = 0 ] || die "run with sudo"; for x in $FRR/bgpd ip ping iptables vtysh; do command -v $x >/dev/null || die "$x is missing, see the package list at the top of this file"; done
  down; mkdir -p "$W"; python3 frrlab/convert.py "$W" || die "config conversion"
  local r i kind addr far x
  for r in "${ROUTERS[@]}" sw h1 h2; do ip netns add "bl-$r"; n "$r" ip link set lo up; done
  for r in "${ROUTERS[@]}"; do n "$r" sysctl -qw net.ipv4.ip_forward=1 net.ipv4.conf.all.rp_filter=0 net.ipv4.conf.default.rp_filter=0; done
  n sw ip link add br0 type bridge; n sw ip link set br0 up
  lan() { ip link add corp netns "bl-$1" type veth peer name "p-$1" netns bl-sw; n sw ip link set "p-$1" master br0 up; n "$1" ip addr add "$2" dev corp; n "$1" ip link set corp up; }
  for r in hub hub2 br1 br2; do
    while read -r i kind addr far; do case $kind in
      dummy) n "$r" ip link add "$i" type dummy; n "$r" ip addr add "$addr" dev "$i"; n "$r" ip link set "$i" up ;;
      lan) case $r in hub*) lan "$r" "$addr" ;; *) x=h${r#br}; ip link add corp netns "bl-$r" type veth peer name eth0 netns "bl-$x"; n "$r" ip addr add "$addr" dev corp; n "$r" ip link set corp up
             n "$x" ip addr add "$([ "$x" = h1 ] && echo $H1 || echo $H2)/24" dev eth0; n "$x" ip link set eth0 up; n "$x" ip route add default via "${addr%/*}" ;; esac ;;
      tunnel) # each pair is created once, from the hub side; both ends keep their FortiGate names
        [[ $r == hub* ]] && ip link add "$i" netns "bl-$r" type veth peer name "${i%%-*}-$r" netns "bl-$far"
        n "$r" ip addr add "$addr" dev "$i"; n "$r" ip link set "$i" up ;;
    esac; done < "$W/$r.addr"
  done
  lan core 10.50.10.1/24; n core ip link add dc type dummy; n core ip addr add $CORE/24 dev dc; n core ip addr add 172.16.20.50/24 dev dc; n core ip link set dc up
  for r in "${ROUTERS[@]}"; do
    mkdir -p "/etc/frr/bl-$r" "/var/run/frr/bl-$r"; cp "$W/$r.conf" "/etc/frr/bl-$r/frr.conf"; : > "/etc/frr/bl-$r/vtysh.conf"; chown -R frr:frr "/etc/frr/bl-$r" "/var/run/frr/bl-$r"
    for x in mgmtd zebra staticd bgpd ospfd; do [ -x $FRR/$x ] && { n "$r" $FRR/$x -d -N "bl-$r" >/dev/null 2>&1 || echo "note: $x did not start in $r"; }; done
  done
  sleep 2; for r in "${ROUTERS[@]}"; do vtysh -N "bl-$r" -b > "$W/$r.load" 2>&1 || { cat "$W/$r.load"; die "FRR rejected the config of $r"; }; done
}

ROWS=(); BAD=0
res() { local s=PASS; [ "$2" = 0 ] || { s=FAIL; BAD=$((BAD+1)); }; echo "$s $1 | $3 | $4"; ROWS+=("| $1 | $3 | $4 | $s |"); }
ok() { "$@"; echo $?; }
up_count() { local r t=0; for r in hub hub2; do t=$((t+$(v $r -c 'show bgp summary json' | python3 -c 'import json,sys
try: print(sum(p["state"]=="Established" for p in json.load(sys.stdin)["ipv4Unicast"]["peers"].values()))
except Exception: print(0)'))); done; echo $t; }
hops() { v "$1" -c "show ip route $2 json" | python3 -c 'import json,sys
try: print(*sorted(h["interfaceName"] for r in next(iter(json.load(sys.stdin).values())) if r.get("selected") for h in r["nexthops"] if h.get("interfaceName") and h.get("fib")))
except Exception: print("none")'; }
settle() { local i; for i in $(seq 1 60); do [ "$(up_count)" = 8 ] && [ "$(hops br1 172.16.10.0/24 | wc -w)" = 4 ] && [ "$(core_next)" = 10.50.10.4 ] && n h1 ping -c1 -W1 $CORE >/dev/null 2>&1 && return 0; sleep 2; done; return 1; }
core_next() { n core ip route get $H1 | sed -nE 's/.* via ([0-9.]+).*/\1/p'; }
outage() { # label command... : seconds without replies, from a 20/s ping through the fault
  local f=$W/ping; n h1 ping -n -i 0.05 -c 900 -W 1 $CORE > "$f" 2>&1 & local p=$!; sleep 3; "$@"; wait $p
  python3 - "$f" <<'P'
import re,sys
s=sorted({int(x) for x in re.findall(r"icmp_seq=(\d+) ttl", open(sys.argv[1]).read())}); s=[0]+s+[901]
print(f"{max(b-a-1 for a,b in zip(s,s[1:]))*0.05:.1f}")
P
}
le() { python3 -c "import sys; sys.exit(not float('$1') <= $2)"; echo $?; }
busy() { # the branch 1 tunnel that carries the test traffic, by packet count
  local t b=() a m=0 best=none i=0 l=(inet-hub mpls-hub inet-hub2 mpls-hub2)
  for t in "${l[@]}"; do b+=("$(n br1 cat "/sys/class/net/$t/statistics/tx_packets")"); done
  n h1 ping -n -q -i 0.02 -c 100 -W 1 $CORE >/dev/null 2>&1
  for t in "${l[@]}"; do a=$(( $(n br1 cat "/sys/class/net/$t/statistics/tx_packets") - b[i] )); i=$((i+1)); [ $a -gt $m ] && { m=$a; best=$t; }; done; echo "$best"; }
silent() { local a=-I c; [ "$1" = on ] || a=-D; for c in OUTPUT FORWARD; do n hub iptables $a $c -j DROP; done; }   # hub 1 stops sending, links stay up

tests() {
  local x y
  settle; x=$?; y=$(up_count); res R1 $x "All BGP sessions up and routes settled" "$y of 8 sessions"; [ $x = 0 ] || { for r in hub br1; do v $r -c 'show bgp summary'; v $r -c 'show ip route'; done; }
  x=$(hops br1 172.16.10.0/24); res R2 $([ "$(wc -w <<<"$x")" = 4 ]; echo $?) "Branch keeps every path to the data center" "$x"
  x=$(core_next); res R3 $([ "$x" = 10.50.10.4 ]; echo $?) "Core sends replies through hub 1" "next hop $x"
  x=$(ok n h1 ping -c3 -W1 $H2 2>&1 | tail -1); res R4 "$x" "Branch 1 reaches branch 2" "$([ "$x" = 0 ] && echo yes || echo no)"
  v br1 -c 'conf t' -c 'route-map LEAK permit 10' -c 'exit' -c 'ip route 192.168.77.0/24 blackhole' -c 'router bgp 65211' -c 'address-family ipv4 unicast' -c 'network 192.168.77.0/24' -c 'neighbor 10.255.1.1 route-map LEAK out' >/dev/null
  sleep 3; v br1 -c 'clear bgp ipv4 unicast 10.255.1.1 soft out'   # FRR does not re-announce by itself after a filter change
  for x in $(seq 1 25); do   # eBGP may hold a new announcement for up to 30 s
    v hub -c 'show bgp ipv4 unicast neighbors 10.255.1.2 received-routes' | grep -q '192\.168\.77\.0' && break; sleep 2; done
  sleep 2; x=$(v hub -c 'show bgp ipv4 unicast neighbors 10.255.1.2 received-routes' | grep -c '192\.168\.77\.0'); y=$(hops hub 192.168.77.0/24)
  [ "$x" -ge 1 ] || { echo "--- R5 diagnostics"; v br1 -c 'show ip route static'; v br1 -c 'show bgp ipv4 unicast 192.168.77.0/24'; v br1 -c 'show running-config' | grep -nE '77\.0|10\.255\.1\.1 '; v br1 -c 'show bgp ipv4 unicast neighbors 10.255.1.1 advertised-routes'; vtysh -N bl-br1 -c 'conf t' -c 'ip route 192.168.77.0/24 blackhole'; }
  res R5 $([ "$x" -ge 1 ] && { [ -z "$y" ] || [ "$y" = none ]; }; echo $?) "Hub refuses a route the branch does not own" "offered $x, installed ${y:-none}"
  v br1 -c 'conf t' -c 'router bgp 65211' -c 'address-family ipv4 unicast' -c 'neighbor 10.255.1.1 route-map TO-HUB out' -c 'no network 192.168.77.0/24' -c 'exit' -c 'exit' -c 'no ip route 192.168.77.0/24 blackhole' -c 'no route-map LEAK' >/dev/null; v br1 -c 'clear bgp ipv4 unicast 10.255.1.1 soft out'
  # branch 2 loses hub 2: hub 2 now knows branch 2 only through OSPF (tagged) and must not offer it to branch 1
  n br2 ip link set inet-hub2 down; n br2 ip link set mpls-hub2 down; sleep 8
  x=$(v hub2 -c 'show ip route 10.50.22.0/24' | grep -c 'Known via "ospf"'); y=$(hops br1 10.50.22.0/24)
  res R6 $([ "$x" -ge 1 ] && [ -n "$y" ] && [[ $y != *hub2* ]]; echo $?) "Tagged routes do not loop from OSPF into BGP" "hub 2 has it by OSPF: $x, branch 1 uses: $y"
  n br2 ip link set inet-hub2 up; n br2 ip link set mpls-hub2 up; settle
  y=$(busy); x=$(outage n br1 ip link set "$y" down); res R7 "$(le "$x" 3)" "The link carrying the traffic goes down" "$y cut, $x s without replies, then on $(busy)"; n br1 ip link set "$y" up; settle
  x=$(outage silent on); y=$(core_next); res R8 "$([ "$(le "$x" 20)" = 0 ] && [ "$y" = 10.50.10.5 ]; echo $?)" "Hub 1 goes silent, no link-down signal" "$x s without replies, then next hop $y"
  silent off; settle; res R9 $? "Hub 1 returns and is preferred again" "next hop $(core_next)"
  for x in inet-hub mpls-hub inet-hub2 mpls-hub2; do n br1 ip link set $x down; done; sleep 5
  n br1 ip route show default | grep -q port1 || BLIND=1   # without a default route this test would prove nothing
  y=$(n br1 cat /sys/class/net/port1/statistics/tx_packets); n h1 ping -c3 -W1 $CORE >/dev/null 2>&1; x=$?; y=$(( $(n br1 cat /sys/class/net/port1/statistics/tx_packets) - y ))
  res R10 $([ $x != 0 ] && [ $y = 0 ] && [ -z "${BLIND:-}" ]; echo $?) "All links down: company traffic does not follow the default route" "$y packets on the internet port, default route present: $([ -z "${BLIND:-}" ] && echo yes || echo no)"
  for x in inet-hub mpls-hub inet-hub2 mpls-hub2; do n br1 ip link set $x up; done; settle; res R11 $? "Everything recovers" "$(up_count) of 8 sessions"
}

report() {
  mkdir -p evidence
  { echo "# Routing lab results"; echo; echo "$(date -u '+%Y-%m-%d %H:%M UTC') · $($FRR/bgpd --version | head -1) · commit $(git -c safe.directory="*" rev-parse --short HEAD 2>/dev/null || echo unknown)"; echo
    echo "Real BGP and OSPF on FRR, with policy converted from the FortiGate configs. No FortiGate, IPsec or SD-WAN probes are involved, so"
    echo "R8 shows what routing timers alone achieve. The SD-WAN probes are designed to react sooner."; echo
    echo "| # | Test | Result | |"; echo "|---|---|---|---|"; printf '%s\n' "${ROWS[@]}"; } > "$OUT"
  [ -z "${GITHUB_STEP_SUMMARY:-}" ] || cat "$OUT" >> "$GITHUB_STEP_SUMMARY"
  [ -z "${SUDO_UID:-}" ] || chown -R "$SUDO_UID:${SUDO_GID:-$SUDO_UID}" evidence
  echo "== $((${#ROWS[@]}-BAD)) of ${#ROWS[@]} passed. Saved: $OUT"
}

case "${1:-run}" in
  down) down ;;
  run|keep) build; tests; report; [ "${1:-run}" = keep ] || down; [ $BAD = 0 ] ;;
  *) echo "usage: lab.sh [run|keep|down]"; exit 2 ;;
esac
