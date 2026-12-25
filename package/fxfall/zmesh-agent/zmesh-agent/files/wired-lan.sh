#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
#
# LAN side of a unit that joined the mesh over a cable (zmesh-agent starts
# this, see zmesh_wired_lan_tick). Without it every such unit stays a router at
# 192.168.1.1 with a DHCP server of its own, and several on one switch clash.
#
#   wired-lan <bridge> adopt         the controller has let this unit in and set
#                                    up its Wi-Fi: DHCP server off, LAN to DHCP
#                                    client. Undone when no lease arrives.
#   wired-lan <bridge> check live|lost  every minute after that; the word says
#                                    whether the controller is heard
#
# network.lan.mesh_wired: '1' = LAN is DHCP client because of us, 'dhcp' = only
# the DHCP server is off (the user had given the LAN an address of its own).
# zmesh-agent --fttr-unbind reads it to go back to a standalone router.
#
# The pending marker and the backup directory are those of the FTTR adoption:
# zmesh-agent.init puts the backup back after a power cut in between.

BR="$1"
PENDING=/etc/zte-mesh-net-pending
BACKUP=/etc/zmesh-adopt-backup
CONFIG=/etc/config
RUN=/tmp/zmesh-wired-lan
RESCUE=192.168.1.1
LEASE_WAIT=45

log() {
	logger -t zmesh-wired-lan -p "daemon.$1" "$2"
}

lan_get() {
	uci -q get "network.lan.$1"
}

# A DHCP server other than this unit answers on the bridge. dnsmasq.init looks
# for one the same way.
dhcp_server_there() {
	udhcpc -n -q -s /bin/true -t 3 -T 2 -i "$BR" >/dev/null 2>&1
}

lease_ok() {
	local st
	st="$(ubus call network.interface.lan status 2>/dev/null)" || return 1
	[ "$(echo "$st" | jsonfilter -e '@.proto')" = "dhcp" ] &&
		[ "$(echo "$st" | jsonfilter -e '@.up')" = "true" ] &&
		[ -n "$(echo "$st" | jsonfilter -e '@["ipv4-address"][0].address')" ]
}

dhcp_server_off() {
	uci set dhcp.lan.ignore='1'
	uci set dhcp.lan.dhcpv4='disabled'
	uci set dhcp.lan.dhcpv6='disabled'
	uci set dhcp.lan.ra='disabled'
	uci set dhcp.lan.ndp='disabled'
}

restart_dhcp_server() {
	/etc/init.d/dnsmasq restart
	/etc/init.d/odhcpd reload
}

# Wi-Fi clients that got an address from this unit ask for a new one
kick_wifi_clients() {
	local ap mac
	for ap in $(ubus list 'hostapd.*' 2>/dev/null); do
		for mac in $(ubus call "$ap" get_clients 2>/dev/null |
			     grep -oE '"([0-9a-f]{2}:){5}[0-9a-f]{2}": *\{' | cut -d'"' -f2); do
			ubus call "$ap" del_client \
				"{\"addr\":\"$mac\",\"reason\":5,\"deauth\":true,\"ban_time\":0}"
		done
	done
}

adopt() {
	local f i=0

	[ "$(uci -q get zmesh.global.wired_lan_auto)" = "0" ] && return 0
	[ -e "$PENDING" ] && return 0
	[ -e "/sys/class/net/$BR/brif/pon" ] && return 0
	[ "$(lan_get proto)" = "static" ] || return 0
	[ -z "$(lan_get mesh_wired)" ] || return 0
	# Not together with changes the user has not saved yet
	[ -z "$(uci -q changes network; uci -q changes dhcp)" ] || return 0
	# A default route that does not leave through the bridge: this unit is
	# a router with an Internet line of its own
	ip -4 route show default | sed 's/$/ /' | grep -v " dev $BR " | grep -q . && return 0
	if ! dhcp_server_there; then
		log notice "no DHCP server answers on $BR, LAN left as it is"
		return 0
	fi

	case "$(lan_get ipaddr)" in
	"$RESCUE"|"$RESCUE"/*) ;;
	*)
		# An address set by the user stays, two DHCP servers do not
		[ "$(uci -q get dhcp.lan.ignore)" = "1" ] && return 0
		log notice "joined over a cable: DHCP server off, LAN address kept"
		dhcp_server_off
		uci set network.lan.mesh_wired='dhcp'
		uci commit dhcp
		uci commit network
		restart_dhcp_server
		kick_wifi_clients
		return 0
		;;
	esac

	rm -rf "$BACKUP" "$RUN"
	mkdir -m 700 "$BACKUP" || return 1
	for f in network dhcp; do
		cp -f "$CONFIG/$f" "$BACKUP/$f" || return 1
	done
	echo 'reason=wired_lan' > "$PENDING" || return 1
	sync

	log notice "joined over a cable: DHCP server off, LAN to DHCP client"
	dhcp_server_off
	uci set network.lan.proto='dhcp'
	uci -q delete network.lan.ipaddr
	uci -q delete network.lan.netmask
	uci set network.lan.mesh_wired='1'
	uci commit dhcp
	uci commit network
	restart_dhcp_server
	/etc/init.d/network reload

	while [ "$i" -lt "$LEASE_WAIT" ]; do
		sleep 1
		i=$((i + 1))
		# Unbound meanwhile: the unbind has set the LAN up already
		[ -e "$PENDING" ] || return 0
		if lease_ok; then
			rm -f "$PENDING"
			rm -rf "$BACKUP"
			log notice "LAN has a lease, done"
			kick_wifi_clients
			return 0
		fi
	done

	log warn "no lease within $LEASE_WAIT s, going back to $RESCUE with DHCP server"
	for f in network dhcp; do
		cp -f "$BACKUP/$f" "$CONFIG/$f"
	done
	rm -f "$PENDING"
	rm -rf "$BACKUP"
	restart_dhcp_server
	/etc/init.d/network reload
	return 1
}

# count <name>: one more check in a row that failed; prints the number
count() {
	local n
	n="$(cat "$RUN/$1" 2>/dev/null)"
	n=$((${n:-0} + 1))
	echo "$n" > "$RUN/$1"
	echo "$n"
}

rescue_off() {
	[ -e "$RUN/rescue" ] || return 0
	ip addr del "$RESCUE/24" dev "$BR" 2>/dev/null
	rm -f "$RUN/rescue"
}

check() {
	local gw

	[ "$(lan_get mesh_wired)" = "1" ] && [ "$(lan_get proto)" = "dhcp" ] || return 0
	[ -e "$PENDING" ] && return 0
	mkdir -p "$RUN"

	if ! lease_ok; then
		# No lease and no controller, for example after the cable was
		# pulled for good: reachable at the rescue address, not saved and
		# without DHCP server. With the controller there the address may
		# be its own, so not then.
		if [ "$1" = "live" ]; then
			rm -f "$RUN/nolease"
			rescue_off
		elif [ ! -e "$RUN/rescue" ] && [ "$(count nolease)" -ge 3 ]; then
			log warn "no lease and no controller, reachable at $RESCUE until they are back"
			ip addr add "$RESCUE/24" dev "$BR" && : > "$RUN/rescue"
		fi
		return 0
	fi
	rm -f "$RUN/nolease"
	rescue_off

	# The lease may be from another unit that was still a router itself and
	# has joined since: its gateway is gone, ask again
	gw="$(ip -4 route show default dev "$BR" | sed -n 's/^default via \([0-9.]*\).*/\1/p' | head -n 1)"
	[ -n "$gw" ] || return 0
	ping -c 1 -W 2 "$gw" >/dev/null 2>&1
	# ARP decides, a gateway may refuse pings
	if [ "$?" = "0" ] || awk -v g="$gw" '$1 == g && $3 != "0x0" { f = 1 } END { exit !f }' /proc/net/arp; then
		rm -f "$RUN/nogw"
		return 0
	fi
	[ "$(count nogw)" -ge 3 ] || return 0
	rm -f "$RUN/nogw"
	dhcp_server_there || return 0
	log notice "gateway $gw is gone, asking for a new lease"
	ubus call network.interface.lan down
	ubus call network.interface.lan up
}

[ -n "$BR" ] || exit 1
exec 9> /tmp/zmesh-wired-lan.lock
flock -n 9 || exit 0

case "$2" in
adopt) adopt ;;
check) check "$3" ;;
*) exit 1 ;;
esac
