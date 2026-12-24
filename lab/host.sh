#!/usr/bin/env bash
# BranchLink lab, runs on the Proxmox host as root: host.sh check|up|status|test|down
#   VMs 610 hub, 611 br1, 612 br2. port1=net0 internet, port2=net1 VLAN trunk, port3=net2 "MPLS", port4=net3 guest internet
#   Bridges blinet, blmpls, blguest, bltrunk0-2 (all internal). Test hosts are network namespaces, so they cost no memory.
# Touches only what it created: VMs carry the tag "branchlink", and anything else on those IDs stops the run.
set -uo pipefail
HERE=$(cd "$(dirname "$0")/.." && pwd)
D=${BL_DIR:-/root/branchlink}; IMG=${BL_IMAGE:-$D/fortios.qcow2}; LIC=$D/lic; STORE=${BL_STORE:-tank}
KEY=${BL_KEY:-/root/.ssh/id_rsa}; ISO=${BL_ISO:-/var/lib/vz/template/iso}
SITES=(hub br1 br2); declare -A ID=([hub]=610 [br1]=611 [br2]=612 [hub2]=613) IP=([hub]=10.50.1.4 [hub2]=10.50.1.5 [br1]=10.50.1.11 [br2]=10.50.1.12)
CORE=172.16.10.1; NMS=172.16.20.50
[ -s "$LIC/hub2.lic" ] && SITES+=(hub2)   # second hub joins the lab when a fourth license is there
die() { echo "STOP: $*" >&2; exit 1; }
fgt() { local h=$1; shift; timeout 40 ssh -n -i "$KEY" -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
  -o ConnectTimeout=6 -o LogLevel=ERROR "admin@${IP[$h]}" "$@" 2>&1; }
cli() { local h=$1; shift; fgt "$h" "$(printf '%s\n' "$@")" >/dev/null; }   # config lines, one per argument
ns() { local n=$1; shift; ip netns exec "bl-$n" "$@"; }
ours() { qm config "$1" 2>/dev/null | grep -q '^tags:.*branchlink'; }

check() {
  local bad=0; no() { echo "  MISSING  $*"; bad=1; }; ok() { echo "  ok       $*"; }
  [ "$(id -u)" = 0 ] || no "run as root"
  if [ -f "$IMG" ]; then ok "FortiOS KVM image"; else no "FortiOS KVM image at $IMG"; fi
  for s in "${SITES[@]}"; do if [ -s "$LIC/$s.lic" ]; then ok "license $s"; else no "license $LIC/$s.lic (the free trial cannot run this design, see docs/phase-2.md)"; fi; done
  for s in "${SITES[@]}"; do if qm status "${ID[$s]}" >/dev/null 2>&1 && ! ours "${ID[$s]}"; then no "VM ID ${ID[$s]} belongs to something else"; else ok "VM ID ${ID[$s]}"; fi; done
  if [ "$(free -m | awk '/^Mem/{print $7}')" -ge 7000 ] || ours 610; then ok "memory"; else no "7 GB free memory (stop the Nexus VMs first)"; fi
  if [ "$(egrep -c 'vmx|svm' /proc/cpuinfo)" -gt 0 ]; then ok "nested virtualization"; else no "nested virtualization"; fi
  for n in 10.50.1.0/24 10.50.3.0/24; do ip route show "$n" | grep -qv 'dev bl' && no "$n is already routed elsewhere"; done
  return $bad
}

packages() {
  systemctl mask frr >/dev/null 2>&1   # only the ospfd binary is used, inside a namespace; the host must not start routing
  local want=(genisoimage iperf3 tcpdump snmp frr curl) miss=()
  for p in "${want[@]}"; do dpkg -s "$p" >/dev/null 2>&1 || miss+=("$p"); done
  [ ${#miss[@]} = 0 ] || { apt-get update -qq; DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends "${miss[@]}" >/dev/null || die "apt could not install ${miss[*]}"; }
}

secrets() {
  mkdir -p "$D" "$LIC"; chmod 700 "$D"
  [ -s "$D/secrets" ] && return
  ( umask 077; for k in PSK_{INET,MPLS}_BR{1,2}{,_HUB2} SNMP_AUTH SNMP_PRIV ADMIN_PW; do echo "$k=$(openssl rand -hex 16)"; done > "$D/secrets" )
}

networks() {
  local b out; out=$(ip route show default | awk '{print $5; exit}')
  for b in blinet blmpls blguest; do ip link show $b >/dev/null 2>&1 || ip link add $b type bridge; ip link set $b up; done
  for b in bltrunk0 bltrunk1 bltrunk2; do ip link show $b >/dev/null 2>&1 || ip link add $b type bridge vlan_filtering 1; ip link set $b up; done
  ip addr replace 10.50.1.1/24 dev blinet; ip addr replace 10.50.3.1/24 dev blguest
  sysctl -qw net.ipv4.ip_forward=1
  # lab "internet": web and DNS out through the host, never into private ranges (CallOps, Azure VNet)
  iptables -N BLLAB 2>/dev/null || iptables -F BLLAB
  for n in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16; do iptables -A BLLAB -d $n -j DROP; done
  iptables -A BLLAB -j ACCEPT
  for b in blinet blguest; do
    iptables -C FORWARD -i $b ! -o $b -j BLLAB 2>/dev/null || iptables -I FORWARD -i $b ! -o $b -j BLLAB
    iptables -C FORWARD -o $b -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT 2>/dev/null || iptables -I FORWARD -o $b -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
  done
  for n in 10.50.1.0/24 10.50.3.0/24; do
    iptables -t nat -C POSTROUTING -s $n -o "$out" -j MASQUERADE 2>/dev/null || iptables -t nat -A POSTROUTING -s $n -o "$out" -j MASQUERADE; done
}

host_ns() { # name trunk vlan address gateway
  local v="v-$1"; ip netns list | grep -q "^bl-$1\b" && return
  ip netns add "bl-$1"; ip link add "$v" type veth peer name eth0 netns "bl-$1"
  ip link set "$v" master "$2" up; bridge vlan del dev "$v" vid 1; bridge vlan add dev "$v" vid "$3" pvid untagged
  ns "$1" ip link set lo up; ns "$1" ip link set eth0 up; ns "$1" ip addr add "$4" dev eth0
  [ -z "${5:-}" ] || ns "$1" ip route add default via "$5"
}

test_hosts() {
  host_ns br1-corp bltrunk1 10 10.50.21.10/24 10.50.21.4;   host_ns br1-voice bltrunk1 20 10.50.121.10/24 10.50.121.4
  host_ns br1-guest bltrunk1 30 192.168.30.50/24 192.168.30.1; host_ns br2-corp bltrunk2 10 10.50.22.10/24 10.50.22.4
  host_ns core bltrunk0 10 10.50.10.1/24
  ns core ip addr replace $CORE/24 dev lo; ns core ip addr replace $NMS/24 dev lo
  local c=${BL_ROOT:-}/etc/frr/bl-core r=${BL_ROOT:-}/var/run/frr/bl-core
  mkdir -p $c $r; chown frr:frr $c $r
  cat > $c/ospfd.conf <<EOF
interface eth0
 ip ospf hello-interval 3
 ip ospf dead-interval 12
router ospf
 ospf router-id 10.50.10.1
 network 10.50.10.0/24 area 0
 network 172.16.10.0/24 area 0
 network 172.16.20.0/24 area 0
EOF
  chown frr:frr $c/ospfd.conf
  pgrep -f 'zebra.*bl-core' >/dev/null || ns core /usr/lib/frr/zebra -d -N bl-core
  pgrep -f 'ospfd.*bl-core' >/dev/null || ns core /usr/lib/frr/ospfd -d -N bl-core -f $c/ospfd.conf
}

vm() { # site trunk
  local s=$1 id=${ID[$1]} w; ours "$id" && { qm status "$id" | grep -q running || qm start "$id"; return; }
  w=$(mktemp -d); mkdir -p "$w/openstack/latest" "$w/openstack/content"
  python3 "$HERE/lab/prepare.py" "$HERE/build/$s.conf" "$D/secrets" "$KEY.pub" > "$w/openstack/latest/user_data" || { rm -rf "$w"; die "config for $s"; }
  cp "$LIC/$s.lic" "$w/openstack/content/0000"
  ( umask 077; genisoimage -quiet -R -V config-2 -o "$ISO/bl-$s.iso" "$w" ); rm -rf "$w"
  qm create "$id" --name "bl-$s" --tags branchlink --memory 2048 --cores 1 --cpu host --ostype l26 --scsihw virtio-scsi-pci --serial0 socket \
    --net0 virtio,bridge=blinet --net1 "virtio,bridge=$2" --net2 virtio,bridge=blmpls $([[ $s == hub* ]] || echo --net3 virtio,bridge=blguest) >/dev/null || die "VM $id"
  qm set "$id" --virtio0 "$STORE:0,import-from=$IMG" --ide2 "local:iso/bl-$s.iso,media=cdrom" --boot order=virtio0 >/dev/null || die "disk for $id"
  qm start "$id"; echo "  created bl-$s (VM $id)"
}

up() {
  echo "== preflight"; check || die "fix the MISSING lines, then run again. Nothing was created."
  packages; [ -f "$KEY.pub" ] || die "no SSH key at $KEY.pub"; secrets; networks; test_hosts
  echo "== FortiGates"; vm hub bltrunk0; vm br1 bltrunk1; vm br2 bltrunk2; [ ${#SITES[@]} = 4 ] && vm hub2 bltrunk0
  for i in $(seq 1 40); do
    t=$(fgt hub 'get vpn ipsec tunnel summary' | grep -c 'selectors(total,up): 1/1'); echo "$(date +%T) hub tunnels up: $t/4"
    [ "$t" = 4 ] && break; sleep 15
  done
  status; [ "$t" = 4 ] || die "tunnels are not up. On each device run: diagnose debug cloud-init show"
}

status() {
  for s in "${SITES[@]}"; do echo "== $s"; fgt $s 'get system status' | grep -E '^(Version|License Status)'
    fgt $s 'get vpn ipsec tunnel summary'; fgt $s 'get router info bgp summary' | grep -E '^10\.255\.'; done
}

# ---- acceptance tests (docs/test-plan.md) ----
P=0; F=0
res() { if [ "$2" = 0 ]; then echo "PASS $1 | $3"; P=$((P+1)); else echo "FAIL $1 | $3"; F=$((F+1)); fi; }
yes() { "$@" >/dev/null 2>&1; echo $?; }
tap() { echo "tap${ID[$1]}i$2"; }
rx() { cat "/sys/class/net/$(tap "$1" "$2")/statistics/rx_bytes"; }
path_of() { # namespace tos -> inet|mpls, from what leaves br1 while 1000-byte pings run
  local a b; a=$(rx br1 0); b=$(rx br1 2); ns "$1" ping -q -i 0.05 -c 80 -s 1000 -Q "$2" $CORE >/dev/null 2>&1
  a=$(( $(rx br1 0)-a )); b=$(( $(rx br1 2)-b )); [ $a -gt $b ] && echo inet || echo mpls; }
wait_path() { local i; for i in $(seq 1 12); do [ "$(path_of "$1" "$2")" = "$3" ] && return 0; done; return 1; }
lost() { sed -nE 's/^([0-9]+) packets transmitted, ([0-9]+) received.*/\1 \2/p' "$1" | awk '{print $1-$2}'; }

wan() { local t a=(); for t in inet-hub mpls-hub inet-hub2 mpls-hub2; do a+=("edit $t" "set status $1" next); done; cli br1 "config system interface" "${a[@]}" end; }

restore() { # undo every fault, also when a test is interrupted
  tc qdisc del dev "$(tap br1 2)" root 2>/dev/null; ip link set "$(tap br1 0)" up 2>/dev/null
  wan up; [ -n "${HUB_OFF:-}" ] && { qm start 610 >/dev/null; HUB_OFF=; }
  cli br1 'config router bgp' 'config neighbor' 'edit 10.255.1.1' 'set route-map-out TO-HUB' 'next' 'edit 10.255.2.1' 'set route-map-out TO-HUB' 'next' 'end' \
    'config network' 'delete 99' 'end' 'end'
}

tests() {
  ours 610 || die "lab is not up"; local w x n; w=$(mktemp -d); trap 'restore; rm -rf "$w"' EXIT
  n=$(fgt hub 'get vpn ipsec tunnel summary' | grep -c 'selectors(total,up): 1/1'); res T1 $([ "$n" = 4 ]; echo $?) "hub tunnels up $n/4"
  n=$(fgt hub 'get router info bgp summary' | grep -cE '^10\.255\.[12]\..* [0-9]+$'); x=$(fgt hub 'get router info routing-table details 10.50.21.0/24' | grep -cE 'inet-br1|mpls-br1')
  res T2 $([ "$n" = 4 ] && [ "$x" -ge 2 ]; echo $?) "BGP sessions $n/4, next hops to br1 $x"
  x=$(path_of br1-voice 0xb8); n=$(path_of br1-corp 0); res T3 $([ "$x/$n" = mpls/inet ]; echo $?) "voice on $x, business on $n"
  tc qdisc add dev "$(tap br1 2)" root netem loss 20%; sleep 20; wait_path br1-voice 0xb8 inet; x=$?
  n=$(fgt br1 'get vpn ipsec tunnel summary' | grep -c 'selectors(total,up): 1/1'); res T4 $([ $x = 0 ] && [ "$n" = 2 ]; echo $?) "20% loss on MPLS: voice moved=$([ $x = 0 ] && echo yes || echo no), tunnels up $n/2"
  tc qdisc del dev "$(tap br1 2)" root; sleep 10; wait_path br1-voice 0xb8 mpls; res T6 $? "voice returned to MPLS after recovery"
  tcpdump -q -ni any -w "$w/failover.pcap" 'esp or udp port 4500' >/dev/null 2>&1 & x=$!
  ns br1-corp ping -i 0.1 -c 300 $CORE > "$w/ping" 2>&1 & n=$!; sleep 5; ip link set "$(tap br1 0)" down; wait $n
  kill $x; ip link set "$(tap br1 0)" up; n=$(lost "$w/ping"); res T5 $([ "${n:-999}" -le 50 ]; echo $?) "internet link cut: ${n:-?} of 300 pings lost at 10/s"
  mkdir -p "$D/pcap"; cp "$w/failover.pcap" "$D/pcap/" 2>/dev/null; res T10 $([ -s "$D/pcap/failover.pcap" ]; echo $?) "capture saved, open it to confirm the switch"
  sleep 45
  cli br1 'config router bgp' 'config neighbor' 'edit 10.255.1.1' 'unset route-map-out' 'next' 'edit 10.255.2.1' 'unset route-map-out' 'next' 'end' \
    'config network' 'edit 99' 'set prefix 192.168.77.0 255.255.255.0' 'set network-import-check disable' 'next' 'end' 'end'
  sleep 35; x=$(fgt hub 'get router info bgp neighbors 10.255.1.2 received-routes' | grep -c '192\.168\.77\.0'); n=$(fgt hub 'get router info routing-table bgp' | grep -c '192\.168\.77\.0')
  res T7 $([ "$x" -ge 1 ] && [ "$n" = 0 ]; echo $?) "leaked route: offered $x, installed $n"; restore; sleep 35
  x=$(ns core vtysh -N bl-core -c 'show ip ospf database external' 2>/dev/null | grep -c 'Tag: 65210'); n=$(fgt hub 'get router info bgp network 10.50.21.0/24' | grep -c 'from 0\.0\.0\.0')
  res T8 $([ "$x" -ge 1 ] && [ "$n" = 0 ]; echo $?) "tagged routes in OSPF $x, returned to BGP $n"
  echo "MANUAL T9 | QoS under load: needs a rate-limited link, steps in docs/phase-2.md"
  n=0; for a in 10.50.21.10 10.50.121.10 $CORE 10.255.0.1; do [ "$(yes ns br1-guest ping -c 2 -W 1 $a)" = 0 ] && n=$((n+1)); done
  x=$(yes ns br1-guest curl -sm 8 -o /dev/null http://1.1.1.1); res T11 $([ $n = 0 ] && [ "$x" = 0 ]; echo $?) "guest reached $n of 4 company hosts, website=$([ "$x" = 0 ] && echo yes || echo no)"
  timeout 12 tcpdump -nni blinet -c 1 'tcp dst port 80 and dst host 1.1.1.1' > "$w/nat" 2>/dev/null & n=$!; sleep 2; ns br1-corp curl -sm 8 -o /dev/null http://1.1.1.1; wait $n
  res T12 $(yes grep -q "IP ${IP[br1]}\." "$w/nat") "web traffic leaves as ${IP[br1]}"
  wan down; sleep 20
  timeout 12 tcpdump -nni blinet "dst host $CORE" > "$w/leak" 2>/dev/null & n=$!; sleep 1
  x=$(yes ns br1-corp curl -sm 6 -o /dev/null http://$CORE); ns br1-corp ping -c 3 -W 1 $CORE >/dev/null 2>&1; wait $n
  res T13 $([ ! -s "$w/leak" ] && [ "$x" != 0 ]; echo $?) "WAN down: company packets seen on the internet link: $(wc -l < "$w/leak")"; restore; sleep 30
  # shellcheck disable=SC1091
  . "$D/secrets"; n=0; for a in 10.255.0.1 10.255.0.11 10.255.0.12; do
    ns core snmpget -v3 -l authPriv -u wanmon -a SHA-256 -A "$SNMP_AUTH" -x AES-256 -X "$SNMP_PRIV" -t 3 $a 1.3.6.1.2.1.1.5.0 >/dev/null 2>&1 && n=$((n+1)); done
  res T14a $([ $n = 3 ]; echo $?) "SNMPv3 answers from the monitoring address: $n/3 (alert firing is manual)"
  if [ ${#SITES[@]} = 4 ]; then   # last, because the first hub needs minutes to boot again
    ns br1-corp ping -i 0.1 -c 900 $CORE > "$w/hub" 2>&1 & n=$!; sleep 5; HUB_OFF=1; qm stop 610 >/dev/null; wait $n; n=$(lost "$w/hub")
    res T15 $([ "${n:-999}" -le 200 ]; echo $?) "first hub powered off: ${n:-?} of 900 pings lost at 10/s"; restore
  else echo "SKIP T15 | second hub needs a fourth license"; fi
  echo "== $P passed, $F failed, 2 manual (T9, T14 alerts)"; [ $F = 0 ]
}

down() {
  for s in "${!ID[@]}"; do ours "${ID[$s]}" && { qm stop "${ID[$s]}" >/dev/null 2>&1; qm destroy "${ID[$s]}" --purge >/dev/null && echo "removed bl-$s"; }; rm -f "$ISO/bl-$s.iso"; done
  pkill -f -- '-N bl-core' ; for n in $(ip netns list | awk '/^bl-/{print $1}'); do ip netns del "$n"; done
  for b in blinet blguest; do iptables -D FORWARD -i $b ! -o $b -j BLLAB 2>/dev/null; iptables -D FORWARD -o $b -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT 2>/dev/null; done
  iptables -F BLLAB 2>/dev/null; iptables -X BLLAB 2>/dev/null; out=$(ip route show default | awk '{print $5; exit}')
  for n in 10.50.1.0/24 10.50.3.0/24; do iptables -t nat -D POSTROUTING -s $n -o "$out" -j MASQUERADE 2>/dev/null; done
  for b in blinet blmpls blguest bltrunk0 bltrunk1 bltrunk2; do ip link del $b 2>/dev/null; done
  echo "lab removed. Image, licenses and secrets kept in $D"
}

case "${1:-}" in check) check ;; up) up ;; status) status ;; test) tests ;; down) down ;; *) echo "usage: host.sh check|up|status|test|down"; exit 2 ;; esac
