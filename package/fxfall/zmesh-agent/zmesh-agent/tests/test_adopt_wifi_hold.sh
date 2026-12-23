#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
#
# Host test for adopt-wifi-hold: only untouched open factory-default APs go
# off, only in the uncommitted state netifd reads, and release, a reboot
# (empty /tmp/.uci) or a change by the user brings them back.
#
#   UCODE=/path/to/ucode [UCODE_LIB=/path/to/lib] [UCI=/path/to/uci] \
#       sh tests/test_adopt_wifi_hold.sh
#
# Needs a host uci and a host ucode with the uci and fs modules. Each case
# runs in a private user + mount namespace (unshare -rm) with scratch
# directories bound over /etc and /tmp; ubus and logger are stubs.

set -eu

HERE="$(cd "$(dirname "$0")" && pwd)"
UCODE="${UCODE:-ucode}"
UCI="${UCI:-uci}"
UCODE_LIB="${UCODE_LIB:-}"
export UCODE UCI UCODE_LIB
T="$(mktemp -d -p "$HOME")"
trap 'rm -rf "$T"' EXIT
fails=0

mkdir -p "$T/bin"
cp "$HERE/../files/adopt-wifi-hold.uc" "$T/hold.uc"
printf '#!/bin/sh\nLD_LIBRARY_PATH="$UCODE_LIB" exec "$UCI" "$@"\n' > "$T/bin/uci"
printf '#!/bin/sh\nexit 0\n' > "$T/bin/logger"
# Busy for the first two status calls, as while hostapd takes the APs down
cat > "$T/bin/ubus" <<'EOF'
#!/bin/sh
echo "$*" >> /tmp/ubus.log
case "$*" in
*status*)
	[ "$(grep -c status /tmp/ubus.log)" -le 2 ] && p=true || p=false
	echo "{\"radio0\":{\"up\":true,\"pending\":$p}}"
	;;
esac
EOF
chmod +x "$T/bin/"*

# case_ <name> <shell commands>: $H runs adopt-wifi-hold, off lists the APs
# netifd would leave out
case_() {
	rm -rf "$T/etc" "$T/tmp"
	mkdir -p "$T/etc/config" "$T/tmp"
	cat > "$T/etc/config/wireless" <<EOF
config wifi-device 'radio0'
	option type 'mac80211'
	option band '2g'

config wifi-device 'radio1'
	option type 'mac80211'
	option band '5g'

config wifi-iface 'default_radio0'
	option device 'radio0'
	option network 'lan'
	option mode 'ap'
	option ssid 'ZWRT-2G'
	option encryption 'none'
	option disabled '0'

config wifi-iface 'default_radio1'
	option device 'radio1'
	option network 'lan'
	option mode 'ap'
	option ssid 'ZWRT-5G'
	option encryption 'none'
	option disabled '0'
EOF
	if unshare -rm sh -c '
		T="$1"
		export PATH="$T/bin:$PATH" LD_LIBRARY_PATH="$UCODE_LIB"
		H="$UCODE $T/hold.uc"
		# mount(8) needs the real /etc
		mount --bind "$T/tmp" /tmp && mount --bind "$T/etc" /etc || exit 90
		off() {
			local r= s
			for s in $(uci show wireless | sed -n "s/^wireless\.\([^.]*\)=wifi-iface$/\1/p"); do
				[ "$(uci -q get wireless.$s.disabled)" = 1 ] && r="$r $s"
			done
			[ "${r# }" = "$1" ] || { echo "off:$r, not: $1"; exit 1; }
		}
		# A commit by LuCI: rpcd does not read /tmp/.uci
		luci() {
			mv /tmp/.uci /tmp/.uci-hold
			for s in "$@"; do uci set "wireless.$s"; done
			uci commit wireless
			rm -rf /tmp/.uci; mv /tmp/.uci-hold /tmp/.uci
		}
		flash() { rm -rf /tmp/.uci /tmp/zmesh-adopt-wifi-hold; off "$1"; }
		cp /etc/config/wireless /tmp/orig
		set -e
		eval "$2"
	' sh "$T" "$2"; then
		echo "ok   $1"
	else
		echo "FAIL $1"
		fails=$((fails + 1))
	fi
}

SAME='cmp /tmp/orig /etc/config/wireless;'

case_ "factory default off, flash untouched, waits for netifd" "
	\$H hold; off 'default_radio0 default_radio1'; $SAME
	grep -q 'network reload' /tmp/ubus.log
	[ \$(grep -c status /tmp/ubus.log) = 3 ]"
case_ "release brings them back" "
	\$H hold; \$H release; off ''; $SAME
	[ ! -e /tmp/zmesh-adopt-wifi-hold ]; [ -z \"\$(uci changes wireless)\" ]"
case_ "reboot brings them back" "
	\$H hold; rm -rf /tmp/.uci /tmp/zmesh-adopt-wifi-hold; off ''; $SAME"
case_ "release keeps other uncommitted changes" "
	uci set wireless.radio0.channel=11
	\$H hold; \$H release; off ''; [ \"\$(uci get wireless.radio0.channel)\" = 11 ]"
case_ "profile after release is on in flash" "
	\$H hold; \$H release
	uci set wireless.default_radio0.ssid=Home; uci set wireless.default_radio0.disabled=0
	uci commit wireless; off ''; ! grep -q \"disabled '1'\" /etc/config/wireless"
case_ "second hold keeps the list" "
	\$H hold; \$H hold; [ \$(wc -l < /tmp/zmesh-adopt-wifi-hold) = 2 ]
	\$H release; off ''"
case_ "second hold adds to the list" "
	uci set wireless.default_radio0.ssid=Cafe; uci commit; \$H hold; off default_radio1
	luci default_radio0.ssid=ZWRT-2G; \$H hold; off 'default_radio0 default_radio1'
	\$H release; off ''"
case_ "check: nothing changed, nothing done" "
	\$H hold; rm /tmp/ubus.log; \$H check; off 'default_radio0 default_radio1'; $SAME
	[ ! -e /tmp/ubus.log ]"
case_ "check without a hold" "
	\$H check; off ''; $SAME [ ! -e /tmp/ubus.log ]"
case_ "LuCI sets up one AP: it comes on, the other stays off" "
	\$H hold; rm /tmp/ubus.log
	luci default_radio0.ssid=Home default_radio0.encryption=psk2 default_radio0.key=12345678
	off 'default_radio0 default_radio1'
	\$H check; off default_radio1; grep -q 'network reload' /tmp/ubus.log
	[ \"\$(cat /tmp/zmesh-adopt-wifi-hold)\" = default_radio1 ]
	\$H release; off ''"
case_ "LuCI sets up both APs: the hold ends" "
	\$H hold; luci default_radio0.ssid=Home default_radio1.ssid=Home
	\$H check; off ''; [ ! -e /tmp/zmesh-adopt-wifi-hold ]
	[ -z \"\$(uci changes wireless)\" ]"
case_ "LuCI sets up an AP and switches it off: off" "
	\$H hold; luci default_radio0.ssid=Home default_radio0.disabled=1
	\$H check; \$H release; off default_radio0"
case_ "LuCI changes the radio only: still held" "
	\$H hold; luci radio0.channel=11; \$H check; off 'default_radio0 default_radio1'
	flash ''"
case_ "plain uci commit of an AP: on, also in flash" "
	\$H hold; uci set wireless.default_radio0.ssid=Home; uci commit wireless
	off 'default_radio0 default_radio1'
	\$H check; off default_radio1; [ \"\$(uci get wireless.default_radio0.ssid)\" = Home ]
	flash ''"
case_ "plain uci commit of something else: held, not in flash" "
	\$H hold; uci set wireless.radio0.channel=11; uci commit wireless
	\$H check; off 'default_radio0 default_radio1'
	rm /tmp/ubus.log; \$H check; [ ! -e /tmp/ubus.log ]
	flash ''; [ \"\$(uci get wireless.radio0.channel)\" = 11 ]"
case_ "AP deleted: dropped from the list" "
	\$H hold; mv /tmp/.uci /tmp/u; uci delete wireless.default_radio0; uci commit wireless
	rm -rf /tmp/.uci; mv /tmp/u /tmp/.uci
	\$H check; off default_radio1; [ \"\$(cat /tmp/zmesh-adopt-wifi-hold)\" = default_radio1 ]
	! uci changes wireless | grep -q radio0"
case_ "check waits for a release at the same time" "
	\$H hold; for i in 1 2 3 4 5 6; do \$H check & done; \$H release & wait
	off ''; [ ! -e /tmp/zmesh-adopt-wifi-hold ]; $SAME"
case_ "own open name stays on" "
	uci set wireless.default_radio0.ssid=Cafe; uci commit; cp /etc/config/wireless /tmp/orig
	\$H hold; off default_radio1; $SAME"
case_ "default AP with another option stays on" "
	uci set wireless.default_radio0.isolate=1; uci commit
	\$H hold; off default_radio1"
case_ "own open section with the default name stays on" "
	uci rename wireless.default_radio0=guest; uci commit
	\$H hold; off default_radio1"
case_ "encrypted APs stay on, no reload" "
	for r in 0 1; do uci set wireless.default_radio\$r.encryption=psk2
	uci set wireless.default_radio\$r.key=12345678; done; uci commit
	\$H hold; off ''; [ ! -e /tmp/ubus.log ]; [ ! -e /tmp/zmesh-adopt-wifi-hold ]"
case_ "AP the user switched off stays off after release" "
	uci set wireless.default_radio0.disabled=1; uci commit
	\$H hold; \$H release; off default_radio0"
case_ "default name from board.json" "
	echo '{\"wlan\":{\"defaults\":{\"country\":\"DE\",\"ssids\":{\"all\":{\"ssid\":\"Factory\"}}}}}' > /etc/board.json
	uci set wireless.default_radio0.ssid=Factory; uci commit
	\$H hold; off default_radio0"
case_ "no wireless config" "
	rm /etc/config/wireless; \$H hold; \$H release"

[ "$fails" = 0 ] || { echo "$fails failed"; exit 1; }
echo "all passed"
