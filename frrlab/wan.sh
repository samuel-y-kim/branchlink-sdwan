#!/usr/bin/env bash
# WAN lab: what the routing lab leaves out, on Linux and FRR. One branch, one hub, and the networks between them.
#   hosts - sw2 = two links = sw1 - br - internet (net) ------------- hub - data center
#                                      \ MPLS provider: pe1 - p - pe2 /
#   sudo bash frrlab/wan.sh [run|keep|down]      results: evidence/wan-lab.md, evidence/*.pcap, evidence/captures.txt
# Kernel: mpls_router mpls_iptunnel vrf xfrm_interface sch_netem sch_htb. Packages: frr iproute2 iputils-ping iptables iperf3 tcpdump python3-yaml prometheus curl
set -uo pipefail
cd "$(dirname "$0")/.."
FRR=/usr/lib/frr; W=/run/branchlink-wan; EV=evidence; DC=172.16.10.1; WEB=198.51.100.10
NS=(corp voice guest sw1 sw2 br net hub pe1 p pe2); ROUTERS=(pe1 p pe2)
n() { local x=$1; shift; ip netns exec "wl-$x" "$@"; }
v() { local x=$1; shift; vtysh -N "wl-$x" "$@" 2>/dev/null; }
die() { echo "STOP: $*" >&2; exit 1; }
pair() { ip link add "$2" netns "wl-$1" type veth peer name "$4" netns "wl-$3"; n "$1" ip link set dev "$2" up; n "$3" ip link set dev "$4" up; }   # ns if ns if
adr() { n "$1" ip addr add "$3" dev "$2"; }

down() {
  local x p; for x in $(ip netns list 2>/dev/null | awk '/^wl-/{print $1}'); do for p in $(ip netns pids "$x"); do kill "$p" 2>/dev/null; done; done; sleep 1
  for x in $(ip netns list 2>/dev/null | awk '/^wl-/{print $1}'); do ip netns del "$x"; rm -rf "/etc/frr/$x" "/var/run/frr/$x"; done; rm -rf "$W"
}

provider() { # MPLS L3VPN: OSPF and LDP in the core, VPNv4 between the PEs, the customer in VRF CUST
  local r lo; pair pe1 core p c1; pair pe2 core p c2
  adr pe1 core 10.61.1.1/30; adr p c1 10.61.1.2/30; adr pe2 core 10.61.2.1/30; adr p c2 10.61.2.2/30
  adr pe1 lo 10.61.255.1/32; adr p lo 10.61.255.2/32; adr pe2 lo 10.61.255.3/32
  for r in "${ROUTERS[@]}"; do n "$r" sysctl -qw net.mpls.platform_labels=1048575; done
  for r in pe1/core pe2/core p/c1 p/c2; do n "${r%/*}" sysctl -qw "net.mpls.conf.${r#*/}.input=1"; done
  for r in pe1 pe2; do n $r ip link add CUST type vrf table 10; n $r ip link set CUST up; n $r ip link set ce master CUST; done
  adr pe1 ce 10.60.1.1/30; adr pe2 ce 10.60.2.1/30
  for r in "${ROUTERS[@]}"; do
    case $r in pe1) lo=10.61.255.1 ;; p) lo=10.61.255.2 ;; pe2) lo=10.61.255.3 ;; esac
    mkdir -p "/etc/frr/wl-$r" "/var/run/frr/wl-$r"; : > "/etc/frr/wl-$r/vtysh.conf"
    { echo "frr defaults traditional"; echo "hostname $r"
      echo "router ospf"; echo " ospf router-id $lo"; echo " network 10.61.0.0/16 area 0"; echo "exit"
      echo "mpls ldp"; echo " router-id $lo"; echo " address-family ipv4"; echo "  discovery transport-address $lo"
      if [ $r = p ]; then echo "  interface c1"; echo "  exit"; echo "  interface c2"; echo "  exit"; else echo "  interface core"; echo "  exit"; fi; echo " exit-address-family"; echo "exit"
      if [ $r != p ]; then local far=10.61.255.3 id=1; [ $r = pe2 ] && { far=10.61.255.1; id=2; }
        printf '%s\n' "router bgp 64999" " bgp router-id $lo" " no bgp default ipv4-unicast" " neighbor $far remote-as 64999" " neighbor $far update-source lo" " neighbor $far timers connect 5" \
          " address-family ipv4 vpn" "  neighbor $far activate" " exit-address-family" "exit" "router bgp 64999 vrf CUST" " address-family ipv4 unicast" "  redistribute connected" "  label vpn export auto" \
          "  rd vpn export 64999:$id" "  rt vpn both 64999:100" "  export vpn" "  import vpn" " exit-address-family" "exit"; fi
    } > "/etc/frr/wl-$r/frr.conf"
    chown -R frr:frr "/etc/frr/wl-$r" "/var/run/frr/wl-$r"
    for x in mgmtd zebra staticd ospfd ldpd bgpd; do [ $r$x = pbgpd ] && continue; [ -x $FRR/$x ] && { n $r $FRR/$x -d -N "wl-$r" >/dev/null 2>&1 || echo "note: $x did not start in $r"; }; done
    sleep 1; vtysh -N "wl-$r" -b > "$W/$r.load" 2>&1 || { cat "$W/$r.load"; die "FRR rejected the config of $r"; }
  done
}

tunnel() { # name if_id local-ns port local remote : route-based IPsec, AES-256 and SHA-256. Static lab keys, so no IKE
  local name=$1 id=$2 x=$3 port=$4 a=$5 b=$6 k; k() { printf '0x'; printf '%s' "branchlink-$id-$1" | sha256sum | cut -d' ' -f1; }
  for k in "$a $b" "$b $a"; do set -- $k
    n "$x" ip xfrm state add src "$1" dst "$2" proto esp spi "0x$(printf '%s' "$id$1" | sha256sum | cut -c1-7)1" reqid "$id" mode tunnel if_id "$id" replay-window 64 \
      auth-trunc 'hmac(sha256)' "$(k "a$1")" 128 enc 'cbc(aes)' "$(k "e$1")" || die "IPsec state"; done
  n "$x" ip xfrm policy add src 0.0.0.0/0 dst 0.0.0.0/0 dir out if_id "$id" tmpl src "$a" dst "$b" proto esp reqid "$id" mode tunnel
  for k in in fwd; do n "$x" ip xfrm policy add src 0.0.0.0/0 dst 0.0.0.0/0 dir $k if_id "$id" tmpl src "$b" dst "$a" proto esp reqid "$id" mode tunnel; done
  n "$x" ip link add "$name" type xfrm dev "$port" if_id "$id"; n "$x" ip link set "$name" mtu 1400 up
}

build() {
  [ "$(id -u)" = 0 ] || die "run with sudo"
  local x; for x in mpls_router mpls_iptunnel vrf xfrm_interface sch_netem sch_htb; do modprobe $x 2>/dev/null || [ -d "/sys/module/$x" ] || die "kernel module $x is missing (Ubuntu: linux-modules-extra-$(uname -r))"; done
  for x in $FRR/ldpd vtysh iperf3 tcpdump iptables prometheus curl; do command -v $x >/dev/null || die "$x is missing"; done
  down; mkdir -p "$W" "$EV"
  for x in "${NS[@]}"; do ip netns add "wl-$x"; n "$x" ip link set lo up; n "$x" sysctl -qw net.ipv4.ip_forward=1 net.ipv4.conf.all.rp_filter=0 net.ipv4.conf.default.rp_filter=0; done
  # access layer: tagged trunks, two uplinks, spanning tree
  pair sw1 rtr br lan; pair sw1 up1 sw2 up1; pair sw1 up2 sw2 up2
  for x in corp voice guest; do pair sw2 "a-$x" "$x" eth0; done
  for x in sw1 sw2; do n $x ip link add br0 type bridge vlan_filtering 1 stp_state 1 forward_delay 400 hello_time 100 max_age 600; done
  n sw1 ip link set br0 type bridge priority 4096
  vlans() { local x=$1 p=$2; n "$x" ip link set "$p" master br0; n "$x" bridge vlan del dev "$p" vid 1; for q in 10 20 30; do n "$x" bridge vlan add dev "$p" vid $q; done; }
  for x in rtr up1 up2; do vlans sw1 $x; done; for x in up1 up2; do vlans sw2 $x; done
  local id; for x in corp:10 voice:20 guest:30; do id=${x#*:}; x=${x%:*}; n sw2 ip link set "a-$x" master br0; n sw2 bridge vlan del dev "a-$x" vid 1; n sw2 bridge vlan add dev "a-$x" vid "$id" pvid untagged; done
  n sw1 ip link set br0 up; n sw2 ip link set br0 up
  for id in 10 20 30; do n br ip link add link lan name lan.$id type vlan id $id; done
  # guest VRF with its own uplink
  pair br port4 net to-guest; n br ip link add GUEST type vrf table 30; n br ip link set GUEST up; n br ip link set lan.30 master GUEST; n br ip link set port4 master GUEST
  for id in 10 20 30; do n br ip link set lan.$id up; done
  adr br lan.10 10.50.21.4/24; adr br lan.20 10.50.121.4/24; adr br lan.30 192.168.30.1/24
  adr corp eth0 10.50.21.10/24; adr voice eth0 10.50.121.10/24; adr guest eth0 192.168.30.50/24
  n corp ip route add default via 10.50.21.4; n voice ip route add default via 10.50.121.4; n guest ip route add default via 192.168.30.1
  # underlay: internet and MPLS
  pair br port1 net to-br; pair hub port1 net to-hub; pair br port3 pe1 ce; pair hub port3 pe2 ce
  adr br port1 203.0.113.2/30; adr net to-br 203.0.113.1/30; adr hub port1 203.0.113.6/30; adr net to-hub 203.0.113.5/30; adr br port4 203.0.113.10/30; adr net to-guest 203.0.113.9/30
  n net ip link add web type dummy; n net ip link set web up; adr net web $WEB/24
  adr br port3 10.60.1.2/30; adr hub port3 10.60.2.2/30
  n br ip route add default via 203.0.113.1; n hub ip route add default via 203.0.113.5; n br ip route add default via 203.0.113.9 vrf GUEST
  n br ip route add 10.60.2.0/30 via 10.60.1.1; n hub ip route add 10.60.1.0/30 via 10.60.2.1
  for x in br hub; do n $x ip route add blackhole 10.0.0.0/8 metric 254; n $x ip route add blackhole 172.16.0.0/12 metric 254; done
  n br iptables -t nat -A POSTROUTING -s 10.50.0.0/16 -o port1 -j MASQUERADE; n br iptables -t nat -A POSTROUTING -o port4 -j MASQUERADE
  n hub ip link add dc type dummy; n hub ip link set dc up; adr hub dc $DC/24
  provider
  # overlay
  tunnel inet-hub 1 br port1 203.0.113.2 203.0.113.6; tunnel inet-br1 1 hub port1 203.0.113.6 203.0.113.2
  tunnel mpls-hub 2 br port3 10.60.1.2 10.60.2.2;     tunnel mpls-br1 2 hub port3 10.60.2.2 10.60.1.2
  adr hub inet-br1 10.255.1.1/30; adr br inet-hub 10.255.1.2/30; adr hub mpls-br1 10.255.2.1/30; adr br mpls-hub 10.255.2.2/30
  for x in br hub; do n $x iptables -t mangle -A PREROUTING -m dscp --dscp-class EF -j MARK --set-mark 46; n $x iptables -t mangle -A OUTPUT -m dscp --dscp-class EF -j MARK --set-mark 46; n $x ip rule add fwmark 46 lookup 46 prio 100; done
  for x in 46 main; do n hub ip route add 10.50.0.0/16 dev mpls-br1 table $x; done
  # QoS on the branch MPLS port: 10 Mbit/s, voice first
  n br tc qdisc add dev port3 root handle 1: htb default 20; n br tc class add dev port3 parent 1: classid 1:1 htb rate 10mbit
  n br tc class add dev port3 parent 1:1 classid 1:10 htb rate 2mbit ceil 10mbit prio 0; n br tc class add dev port3 parent 1:1 classid 1:20 htb rate 5mbit ceil 10mbit prio 1
  n br tc filter add dev port3 parent 1: protocol ip u32 match ip dsfield 0xb8 0xfc flowid 1:10
}

ROWS=(); BAD=0
res() { local s=PASS; [ "$2" = 0 ] || { s=FAIL; BAD=$((BAD+1)); }; echo "$s $1 | $3 | $4"; ROWS+=("| $1 | $3 | $4 | $s |"); }
until_ok() { local t=$1 i; shift; for i in $(seq 1 "$t"); do "$@" >/dev/null 2>&1 && return 0; sleep 1; done; return 1; }
cap() { n "$1" timeout "$5" tcpdump -U -nn -i "$2" -c "$4" -w "$EV/$3.pcap" "${@:6}" >>"$W/capture.log" 2>&1 & sleep 1.5; }   # ns if name count seconds filter
show() { tcpdump -nn -e -r "$EV/$1.pcap" 2>/dev/null; }
tx() { n br cat "/sys/class/net/$1/statistics/tx_packets"; }
path_of() { local a b; a=$(tx inet-hub); b=$(tx mpls-hub); n "$1" ping -nq -i 0.02 -c 50 -W 1 -Q "$2" $DC >/dev/null 2>&1; a=$(( $(tx inet-hub)-a )); b=$(( $(tx mpls-hub)-b )); [ $a -gt $b ] && echo inet || echo mpls; }
on() { n br ip route show table "$1" | grep -q "^172.16.10.0/24 dev $2-hub"; }
moved() { local t0=$1 i; shift; for i in $(seq 1 600); do "$@" && { python3 -c "import time;print(f'{time.time()-$t0:.1f}')"; return; }; sleep 0.1; done; echo 99; }
le() { python3 -c "import sys; sys.exit(not float('${1:-999}') <= $2)" 2>/dev/null; echo $?; }
udp_loss() { python3 -c 'import json,sys
try: print(round(json.load(open(sys.argv[1]))["end"]["sum"]["lost_percent"],1))
except Exception: print(999)' "$1"; }

tests() {
  local x y t
  cap pe1 core control 60 25 'tcp port 179 or proto ospf or port 646'
  until_ok 60 sh -c "[ \$(vtysh -N wl-p -c 'show mpls ldp neighbor' 2>/dev/null | grep -c OPERATIONAL) = 2 ]"; x=$?; res W1 $x "MPLS label exchange (LDP) in the provider core" "$(v p -c 'show mpls ldp neighbor' | grep -c OPERATIONAL) of 2 neighbors"
  until_ok 60 ip netns exec wl-br ping -c1 -W1 10.60.2.2; res W2 $? "Branch reaches hub across the MPLS VPN" "$(n br ping -nq -c5 -i 0.2 10.60.2.2 | sed -nE 's/.* ([0-9.]+% packet loss).*/\1/p')"
  cap pe1 core mpls 6 10 mpls; n br ping -nq -c5 -i 0.2 10.60.2.2 >/dev/null; wait $!
  x=$(show mpls | grep -cE 'MPLS.*label.*label'); res W3 $([ "$x" -ge 1 ]; echo $?) "Customer packets carry transport and VPN labels" "$x packets with two labels"
  x=$(v p -c 'show ip route 10.60.2.0/30' | grep -c 'via'); y=$(n p ip route | grep -c '^10\.60\.'); res W4 $([ "$y" = 0 ]; echo $?) "Provider core has no customer routes" "$y customer routes on P"
  # steering
  n br env STEER_STATE="$W/links.json" python3 -u frrlab/steer.py 172.16.10.0/24 inet=inet-hub=10.255.1.1 mpls=mpls-hub=10.255.2.1 > "$W/steer.br" 2>&1 &
  n hub python3 -u frrlab/steer.py 10.50.0.0/16 inet=inet-br1=10.255.1.2 mpls=mpls-br1=10.255.2.2 > "$W/steer.hub" 2>&1 &
  until_ok 60 ip netns exec wl-corp ping -c1 -W1 $DC; res W5 $? "Host reaches the data center through IPsec" "corp VLAN to $DC"
  sleep 12; x=$(path_of voice 0xb8); y=$(path_of corp 0); res W6 $([ "$x/$y" = mpls/inet ]; echo $?) "Each application uses its preferred link" "voice on $x, business on $y"
  cap p c1 esp-in-mpls 20 10; n voice ping -nq -c10 -i 0.1 -Q 0xb8 $DC >/dev/null; wait $!
  x=$(show esp-in-mpls | grep -c ESP); y=$(show esp-in-mpls | grep -c "$DC"); res W7 $([ "$x" -ge 5 ] && [ "$y" = 0 ]; echo $?) "Provider sees only encrypted traffic" "$x ESP packets, $y readable"
  # switching
  cap sw1 rtr vlan 30 10 'vlan and icmp'; for x in corp voice; do n $x ping -nq -c4 -i 0.2 $DC >/dev/null; done; n guest ping -nq -c4 -i 0.2 $WEB >/dev/null; wait $!
  x=$(show vlan | grep -oE 'vlan [0-9]+' | sort -u | tr '\n' ' '); res W8 $([ "$x" = "vlan 10 vlan 20 vlan 30 " ]; echo $?) "One trunk carries three tagged VLANs" "$x"
  x=$(n sw2 bridge link | grep -c 'state blocking'); y=$(n sw2 bridge link | awk '/up[12]@/&&/state forwarding/{sub(/@.*/,"",$2);print $2;exit}'); y=${y%:}
  n corp ping -n -i 0.05 -c 700 -W 1 10.50.21.4 > "$W/stp" 2>&1 & t=$!; sleep 2; n sw2 ip link set "$y" down; wait $t
  t=$(python3 - "$W/stp" 700 <<'P'
import re,sys
n=int(sys.argv[2]); s=[0]+sorted({int(x) for x in re.findall(r"icmp_seq=(\d+) ttl",open(sys.argv[1]).read())})+[n+1]
print(f"{max(b-a-1 for a,b in zip(s,s[1:]))*0.05:.1f}")
P
); res W9 $([ "$x" = 1 ] && [ "$(le "$t" 15)" = 0 ]; echo $?) "Spanning tree blocks the spare uplink, then uses it" "$x port blocked, $t s to recover"; n sw2 ip link set "$y" up; sleep 12; until_ok 30 ip netns exec wl-corp ping -c1 -W1 $WEB   # let spanning tree settle
  # guest and NAT
  x=0; for y in 10.50.21.10 10.50.121.10 $DC 10.255.1.1; do n guest ping -c2 -W1 $y >/dev/null 2>&1 && x=$((x+1)); done; n guest ping -c2 -W1 $WEB >/dev/null 2>&1; y=$?
  res W10 $([ $x = 0 ] && [ $y = 0 ]; echo $?) "Guest VRF reaches only the internet" "$x of 4 company addresses, internet $([ $y = 0 ] && echo yes || echo no)"
  cap net to-br nat-company 3 8 "icmp and dst host $WEB"; n corp ping -nq -c4 -i 0.2 $WEB >/dev/null; wait $!
  cap net to-guest nat-guest 3 8 "icmp and dst host $WEB"; n guest ping -nq -c4 -i 0.2 $WEB >/dev/null; wait $!
  x=$(show nat-company | grep -c '203\.0\.113\.2 >'); y=$(show nat-guest | grep -c '203\.0\.113\.10 >'); t=$({ show nat-company; show nat-guest; } | grep -cE '10\.50\.|192\.168\.'); res W11 $([ "$x" -ge 1 ] && [ "$y" -ge 1 ] && [ "$t" = 0 ]; echo $?) "NAT hides inside addresses, each segment on its own uplink" "company $x, guest $y, untranslated $t"
  # brownout: MPLS stays up but loses packets
  n br tc qdisc add dev port3 parent 1:20 handle 20: netem loss 20%; n br tc qdisc add dev port3 parent 1:10 handle 10: netem loss 20%; t=$(date +%s.%N)
  x=$(moved "$t" on 46 inet); n br ping -c5 -i 0.2 -W1 10.255.2.1 >/dev/null 2>&1; y=$?; res W12 $([ "$(le "$x" 15)" = 0 ] && [ $y = 0 ]; echo $?) "20% loss on MPLS: voice moves while the tunnel is still up" "$x s"
  n br tc qdisc del dev port3 parent 1:20; n br tc qdisc del dev port3 parent 1:10; t=$(date +%s.%N); x=$(moved "$t" on 46 mpls); res W13 "$(le "$x" 30)" "Voice returns to MPLS after recovery" "$x s"
  # blackout: internet silently drops everything
  sleep 5; y=$(path_of corp 0); n corp ping -n -i 0.05 -c 600 -W 1 $DC > "$W/cut" 2>&1 & t=$!; cap br port3 failover 400 20 'esp'; sleep 2; n net iptables -I FORWARD -j DROP; wait $t
  x=$(python3 - "$W/cut" 600 <<'P'
import re,sys
n=int(sys.argv[2]); s=[0]+sorted({int(x) for x in re.findall(r"icmp_seq=(\d+) ttl",open(sys.argv[1]).read())})+[n+1]
print(f"{max(b-a-1 for a,b in zip(s,s[1:]))*0.05:.1f}")
P
); res W14 $([ "$(le "$x" 5)" = 0 ] && [ "$y" = inet ] && [ "$(path_of corp 0)" = mpls ]; echo $?) "Internet link silently dead: business traffic moves to MPLS" "was on $y, $x s without replies (target about 2.5 s)"
  # QoS: one link now carries everything, and is overloaded three times
  n hub iperf3 -s -D -B $DC -p 5201 >/dev/null; n hub iperf3 -s -D -B $DC -p 5202 >/dev/null; sleep 1
  n corp iperf3 -c $DC -p 5202 -u -b 30M -l 1200 -t 14 -J > "$W/bulk" 2>&1 & t=$!; sleep 2; n voice iperf3 -c $DC -p 5201 -u -b 1M -l 200 -S 0xb8 -t 8 -J > "$W/ef" 2>&1; wait $t
  x=$(udp_loss "$W/ef"); y=$(udp_loss "$W/bulk"); res W15 $([ "$(le "$x" 1)" = 0 ] && [ "$(le 20 "$y")" = 0 ]; echo $?) "QoS protects voice on an overloaded link" "voice lost $x%, bulk lost $y%"
  n net iptables -D FORWARD -j DROP
  firewall_tests; alert_tests
}

tcp() { n "$1" timeout 3 bash -c "exec 3<>/dev/tcp/$2/$3" 2>/dev/null && echo open || echo closed; }   # from address port
listen() { n "$1" python3 -c "import socket,time
for p in $3:
    s=socket.create_server(('$2',p)); globals()['s%d'%p]=s
time.sleep(900)" & sleep 1; }

firewall_tests() { # the policies of build/br1.conf, enforced in front of the branch
  local a b c; listen net $WEB "(25,80,443)"; listen corp 10.50.21.10 "(8080,)"; listen hub $DC "(8443,)"
  n net ip route add 10.50.0.0/16 via 203.0.113.2     # the worst case: the internet side knows a way in
  sleep 8; a=$(tcp net 10.50.21.10 8080); b=$(tcp corp $WEB 25)
  n br python3 frrlab/firewall.py build/br1.conf inside=lan.10,lan.20 overlay=inet-hub,mpls-hub guest=GUEST,lan.30 port1=port1 port4=port4 > "$W/fw.rules" && n br iptables-restore --noflush < "$W/fw.rules" || die "firewall rules"
  c=$(tcp net 10.50.21.10 8080); res W16 $([ "$a/$c" = open/closed ]; echo $?) "Firewall stops connections from the internet" "inside host $a before, $c after"
  a=$b; b=$(tcp corp $WEB 25); c="$(tcp corp $WEB 80)/$(tcp corp $WEB 443)"; res W17 $([ "$a/$b/$c" = open/closed/open/open ]; echo $?) "Local internet access: web allowed, mail refused" "mail port $a before, $b after; web $c"
  a=$(tcp corp $DC 8443); b=$(tcp hub 10.50.21.10 8080); c=$(tcp guest $WEB 443)/$(tcp guest $DC 8443); res W18 $([ "$a/$b/$c" = open/open/open/closed ]; echo $?) "Firewall lets business through, in both directions" "to DC $a, from DC $b, guest web/DC $c"
}

firing() { n br curl -s 127.0.0.1:9090/api/v1/alerts | python3 -c 'import json,sys
a=[x for x in json.load(sys.stdin)["data"]["alerts"] if x["state"]=="firing"]
print(" ".join(sorted("%s:%s"%(x["labels"]["alertname"],x["labels"].get("link","-")) for x in a)) or "none")' 2>/dev/null; }
fires() { [[ " $(firing) " == *" $1 "* ]]; }
quiet() { [ "$(firing)" = none ]; }

alert_tests() { # Prometheus with the project's rules. Only the waiting times are shorter: minutes become seconds
  local t x y; mkdir -p "$W/prom"; sed -E 's/for: ([0-9]+)m/for: \1s/' monitoring/alerts.yml > "$W/prom/alerts.yml"
  printf '%s\n' 'global: { scrape_interval: 1s, evaluation_interval: 1s }' 'rule_files: [alerts.yml]' 'scrape_configs:' '  - job_name: wan' '    static_configs: [{ targets: ["127.0.0.1:9116"] }]' > "$W/prom/prometheus.yml"
  n br python3 frrlab/exporter.py "$W/links.json" &
  n br prometheus --config.file="$W/prom/prometheus.yml" --storage.tsdb.path="$W/prom/data" --web.listen-address=127.0.0.1:9090 > "$W/prom/log" 2>&1 &
  until_ok 30 n br curl -sf 127.0.0.1:9090/-/ready; sleep 15; until_ok 30 quiet; res W19 $? "A healthy network raises no alert" "$(firing)"
  n br tc qdisc add dev port3 parent 1:20 handle 20: netem loss 30%; n br tc qdisc add dev port3 parent 1:10 handle 10: netem loss 30%; t=$(date +%s.%N)
  y=$(moved "$t" fires WanLossHigh:mpls); res W20 "$(le "$y" 40)" "Packet loss on MPLS raises the loss alert, naming the link" "$y s, firing: $(firing)"
  n br tc qdisc del dev port3 parent 1:20; n br tc qdisc del dev port3 parent 1:10; t=$(date +%s.%N); y=$(moved "$t" quiet); res W21 "$(le "$y" 40)" "The alert clears by itself after recovery" "$y s"
  n net iptables -I FORWARD -j DROP; t=$(date +%s.%N); y=$(moved "$t" fires TunnelDown:inet); res W22 "$(le "$y" 40)" "A dead internet link raises the tunnel alert" "$y s, firing: $(firing)"; n net iptables -D FORWARD -j DROP
  pkill -f frrlab/exporter.py; t=$(date +%s.%N); y=$(moved "$t" fires SiteUnreachable:-); res W23 "$(le "$y" 40)" "Losing contact with the branch raises an alert, not silence" "$y s"
}

report() {
  { echo "# WAN lab results"; echo; echo "$(date -u '+%Y-%m-%d %H:%M UTC') · $($FRR/bgpd --version | head -1) · Linux $(uname -r) · commit $(git -c safe.directory='*' rev-parse --short HEAD 2>/dev/null)"; echo
    echo "Linux and FRR stand in for the vendor devices. Steering is \`frrlab/steer.py\`, not FortiGate SD-WAN. IPsec uses static lab keys, so IKE is not tested."; echo
    echo "| # | Test | Result | |"; echo "|---|---|---|---|"; printf '%s\n' "${ROWS[@]}"; } > $EV/wan-lab.md
  { for x in control mpls esp-in-mpls vlan nat-company nat-guest; do echo "=== $x"; show $x | cut -c1-260 | head -14; done; echo "=== steering decisions, branch"; cat "$W/steer.br"; echo "=== steering decisions, hub"; cat "$W/steer.hub"
    for x in bulk ef; do echo "=== iperf3 $x"; grep -E '"error"|lost_percent|"tos"' "$W/$x"; tail -c 300 "$W/$x"; done; echo "=== firewall rules, branch, with packet counts"; n br iptables -nvL FORWARD; echo "=== P label table"; v p -c 'show mpls table'; echo "=== pe1 customer VRF"; v pe1 -c 'show ip route vrf CUST'; echo "=== pe1 vpnv4"; v pe1 -c 'show bgp ipv4 vpn'
    echo "=== spanning tree, sw2"; n sw2 bridge link; echo "=== vlans, sw2"; n sw2 bridge vlan; echo "=== QoS, br port3"; n br tc -s class show dev port3; } > $EV/captures.txt 2>&1
  [ -z "${GITHUB_STEP_SUMMARY:-}" ] || cat $EV/wan-lab.md >> "$GITHUB_STEP_SUMMARY"
  [ -z "${SUDO_UID:-}" ] || chown -R "$SUDO_UID:${SUDO_GID:-$SUDO_UID}" $EV
  [ $BAD = 0 ] || { echo "--- details"; cat $EV/captures.txt; }
  echo "== $((${#ROWS[@]}-BAD)) of ${#ROWS[@]} passed. Saved: $EV/wan-lab.md"
}

case "${1:-run}" in
  down) down ;;
  run|keep) build; tests; report; [ "${1:-run}" = keep ] || down; [ $BAD = 0 ] ;;
  *) echo "usage: wan.sh [run|keep|down]"; exit 2 ;;
esac
