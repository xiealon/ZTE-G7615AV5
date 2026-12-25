#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
#
# Host test for wired-lan: the LAN of a unit that joined the mesh over a cable
# becomes a DHCP client without a DHCP server, only when another DHCP server is
# there, and goes back when no lease arrives. The unbind script of zmesh-agent
# makes it a router again.
#
#   UCI=/path/to/uci [UCI_LIB=/path/to/lib] [UNBIND=/path/to/unbind.sh] \
#       sh tests/test_wired_lan.sh
#
# Needs a host uci. Each case runs in a private user + mount + net namespace
# (unshare -rmn) with scratch directories bound over /etc and /tmp; everything
# else the script calls is a stub that reads its answers from /tmp.
# UNBIND: output of zmesh_fttr_unbind_script(), optional.

set -eu

HERE="$(cd "$(dirname "$0")" && pwd)"
UCI="${UCI:-uci}"
UCI_LIB="${UCI_LIB:-}"
SH="${SH_BIN:-sh}"
export UCI UCI_LIB SH
T="$(mktemp -d -p "$HOME")"
trap 'rm -rf "${T:?}"' EXIT
fails=0
seq=0

mkdir -p "$T/bin"
cp "$HERE/../files/wired-lan.sh" "$T/wired-lan"
[ -z "${UNBIND:-}" ] || cp "$UNBIND" "$T/unbind.sh"
stub() {
	cat > "$T/bin/$1"
	chmod +x "$T/bin/$1"
}
stub uci <<'EOS'
#!/bin/sh
LD_LIBRARY_PATH="$UCI_LIB" exec "$UCI" "$@"
EOS
stub logger <<'EOS'
#!/bin/sh
shift 4
echo "$*" >> /tmp/log
EOS
stub sleep <<'EOS'
#!/bin/sh
echo x >> /tmp/slept
[ ! -e /tmp/unbind-at ] || [ "$(wc -l < /tmp/slept)" -lt "$(cat /tmp/unbind-at)" ] || rm -f /etc/zte-mesh-net-pending
EOS
# udhcpc: a server answers while /tmp/dhcp-server is there
stub udhcpc <<'EOS'
#!/bin/sh
echo udhcpc >> /tmp/calls
[ -e /tmp/dhcp-server ]
EOS
stub ping <<'EOS'
#!/bin/sh
[ -e /tmp/gw-alive ]
EOS
stub ip <<'EOS'
#!/bin/sh
case "$*" in
"-4 route show default") cat /tmp/routes 2>/dev/null ;;
"-4 route show default dev "*) grep " dev $6" /tmp/routes 2>/dev/null ;;
*) echo "ip $*" >> /tmp/calls ;;
esac
exit 0
EOS
# lan status: up with a lease once /tmp/slept has as many lines as /tmp/lease-at says
stub ubus <<'EOS'
#!/bin/sh
case "$*" in
"call network.interface.lan status")
	n=$(cat /tmp/slept 2>/dev/null | wc -l)
	if [ "$(uci -q get network.lan.proto)" = "static" ]; then
		echo static true 192.168.1.1
	elif [ -e /tmp/lease-at ] && [ "$n" -ge "$(cat /tmp/lease-at)" ]; then
		echo dhcp true 192.168.1.50
	else
		echo dhcp false ""
	fi ;;
"list hostapd.*") echo hostapd.phy0-ap0 ;;
*get_clients) printf '{\n\t"freq": 5180,\n\t"clients": {\n\t\t"02:00:00:00:00:aa": {\n\t\t\t"auth": true\n\t\t}\n\t}\n}\n' ;;
*) echo "ubus $*" >> /tmp/calls ;;
esac
EOS
stub jsonfilter <<'EOS'
#!/bin/sh
read -r proto up addr
case "$2" in *proto*) echo "$proto" ;; *up*) echo "$up" ;; *address*) echo "$addr" ;; esac
EOS

# case_ <name> <shell commands>: $W runs wired-lan br-lan. Each case has a
# directory of its own.
case_() {
	seq=$((seq + 1))
	C="$T/case$seq"
	name="$1"
	mkdir -p "$C/etc/config" "$C/etc/init.d" "$C/tmp"
	cat > "$C/etc/config/network" <<EOF

config interface 'loopback'
	option device 'lo'
	option proto 'static'
	list ipaddr '127.0.0.1/8'

config device
	option name 'br-lan'
	option type 'bridge'
	list ports 'lan1'

config interface 'lan'
	option device 'br-lan'
	option proto 'static'
	option ipaddr '192.168.1.1'
	option netmask '255.255.255.0'
	option ip6assign '60'

config interface 'wan'
	option device 'pon'
	option proto 'dhcp'
EOF
	cat > "$C/etc/config/dhcp" <<EOF

config dhcp 'lan'
	option interface 'lan'
	option start '100'
	option limit '150'
	option leasetime '12h'
	option dhcpv4 'server'
	option dhcpv6 'server'
	option ra 'server'
EOF
	printf "\nconfig zmesh 'global'\n\toption enabled '0'\n\toption role 'agent'\n" > "$C/etc/config/zmesh"
	for s in dnsmasq odhcpd network zmeshd dropbear firewall; do
		printf '#!/bin/sh\necho "%s $1" >> /tmp/calls\n' "$s" > "$C/etc/init.d/$s"
		chmod +x "$C/etc/init.d/$s"
	done
	cp -r "$C/etc/config" "$C/orig"
	: > "$C/tmp/dhcp-server"
	echo 5 > "$C/tmp/lease-at"
	# HOME (and with it $T) may be under /tmp: go in before the bind mounts
	unshare -rmn sh -c '
		cd "$1" || exit 90
		export PATH="$2/bin:$PATH" W="$SH $2/wired-lan br-lan" D="$2" C="$1"
		mount --bind "$1/etc" /etc && mount --bind "$1/tmp" /tmp || exit 90
		get() { uci -q get "$1" || echo -; }
		state() {
			echo "lan $(get network.lan.proto) $(get network.lan.ipaddr) $(get network.lan.mesh_wired)"
			echo "dhcp $(get dhcp.lan.ignore) $(get dhcp.lan.dhcpv4) $(get dhcp.lan.ra)"
			[ ! -e /etc/zte-mesh-net-pending ] || echo pending
			[ ! -e /etc/zmesh-adopt-backup ] || echo backup
			cat /tmp/calls /tmp/log 2>/dev/null
			cmp -s "$C/orig/network" /etc/config/network &&
				cmp -s "$C/orig/dhcp" /etc/config/dhcp && echo unchanged
		}
		calls() { echo "calls: $(cat /tmp/calls 2>/dev/null)"; }
		joined() {
			uci set network.lan.proto=dhcp
			uci set network.lan.mesh_wired=1
			uci commit network
		}
		check() { local i="$2"; while [ "$i" -gt 0 ]; do $W check "$1"; i=$((i - 1)); done; }
		eval "$3"
	' sh "$C" "$T" "$2" > "$C/out" 2>&1 || true
}
want() {
	if grep -qxF -- "$1" "$C/out"; then
		echo "ok   $name: $1"
	else
		echo "FAIL $name: $1"
		sed 's/^/     /' "$C/out"
		fails=$((fails + 1))
	fi
}
want_no() {
	if grep -qF -- "$1" "$C/out"; then
		echo "FAIL $name: not expected: $1"
		sed 's/^/     /' "$C/out"
		fails=$((fails + 1))
	else
		echo "ok   $name: no $1"
	fi
}

case_ join '$W adopt; state'
want "lan dhcp - 1"
want "dhcp 1 disabled disabled"
want "dnsmasq restart"
want "odhcpd reload"
want "network reload"
want 'ubus call hostapd.phy0-ap0 del_client {"addr":"02:00:00:00:00:aa","reason":5,"deauth":true,"ban_time":0}'
want_no pending
want_no backup

case_ no-lease 'rm /tmp/lease-at; $W adopt; state'
want unchanged
want "lan static 192.168.1.1 -"
want_no pending
want_no backup
want_no del_client

case_ no-server 'rm /tmp/dhcp-server; $W adopt; state'
want udhcpc
want unchanged

case_ own-address 'uci set network.lan.ipaddr=192.168.1.2; uci commit network; $W adopt; state'
want "lan static 192.168.1.2 dhcp"
want "dhcp 1 disabled disabled"
want_no "network reload"

case_ address-list 'uci delete network.lan.netmask; uci delete network.lan.ipaddr
	uci add_list network.lan.ipaddr=192.168.1.1/24; uci commit network; $W adopt; state'
want "lan dhcp - 1"

case_ router 'echo "default via 10.0.0.1 dev pppoe-wan proto static" > /tmp/routes; $W adopt; state'
want unchanged
want_no udhcpc
case_ gateway-in-lan 'echo "default via 192.168.1.254 dev br-lan" > /tmp/routes; $W adopt; state'
want "lan dhcp - 1"
case_ switched-off 'uci set zmesh.global.wired_lan_auto=0; uci commit zmesh; $W adopt; state'
want unchanged
case_ unsaved 'uci set dhcp.lan.start=50; $W adopt; uci revert dhcp; state'
want unchanged
case_ other-change-pending 'touch /etc/zte-mesh-net-pending; $W adopt; state'
want unchanged
case_ running 'exec 8> /tmp/zmesh-wired-lan.lock; flock 8; $W adopt; state'
want unchanged

# Unbound during the wait: what the unbind wrote is not touched any more
case_ unbound-meanwhile 'echo 3 > /tmp/unbind-at; rm /tmp/lease-at; $W adopt; state'
want "lan dhcp - 1"

case_ rescue 'joined; rm /tmp/lease-at; check lost 2; calls; check lost 2; cat /tmp/calls
	: > /tmp/calls; echo 0 > /tmp/lease-at; $W check live; cat /tmp/calls'
want "calls: "
want "ip addr add 192.168.1.1/24 dev br-lan"
want "ip addr del 192.168.1.1/24 dev br-lan"
case_ no-rescue-with-controller 'joined; rm /tmp/lease-at; check live 5; calls'
want "calls: "

ROUTE='echo 0 > /tmp/lease-at; echo "default via 192.168.1.1 dev br-lan proto static src 192.168.1.50" > /tmp/routes; '
case_ gateway-alive "joined; $ROUTE"': > /tmp/gw-alive; check live 4; calls'
want "calls: "
case_ gateway-gone "joined; $ROUTE"'check live 2; calls; check live 1; cat /tmp/calls'
want "calls: "
want "ubus call network.interface.lan down"
want "ubus call network.interface.lan up"
case_ gateway-gone-no-server "joined; $ROUTE"'rm /tmp/dhcp-server; check live 3; cat /tmp/calls'
want udhcpc
want_no interface.lan
case_ user-made-it-static 'uci set network.lan.mesh_wired=1; uci commit network; check lost 4; calls'
want "calls: "

if [ -n "${UNBIND:-}" ]; then
	case_ unbind '$W adopt; $SH $D/unbind.sh; state'
	want "lan static 192.168.1.1 -"
	want "dhcp 0 server server"
	case_ unbind-own-address 'uci set network.lan.ipaddr=192.168.1.2; uci commit network
		$W adopt; $SH $D/unbind.sh; state'
	want "lan static 192.168.1.2 -"
	want "dhcp 0 server server"
	case_ unbind-never-switched 'uci set network.lan.ipaddr=192.168.1.2; uci set dhcp.lan.ignore=1
		uci commit; $SH $D/unbind.sh; state'
	want "lan static 192.168.1.2 -"
	want "dhcp 1 server server"
fi

if [ "$fails" -ne 0 ]; then
	echo "$fails check(s) FAILED"
	exit 1
fi
echo "all wired-lan checks passed"
