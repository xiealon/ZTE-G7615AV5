#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
#
# Host test for the IoT and additional networks in sync-local-wifi: which
# radios get them, MAC list and Wi-Fi 5 compatibility on them, clean removal.
#
#   UCODE=/path/to/ucode [UCODE_LIB=/path/to/lib] sh tests/test_sync_local_wifi_extra.sh

set -eu

HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$HERE/../files/sync-local-wifi.uc"
UCODE="${UCODE:-ucode}"
T="$(mktemp -d)"
trap 'rm -rf "$T"' EXIT
fails=0
C="$T/c"
W="$C/wireless"

check() {
	if [ "$2" = "$3" ]; then
		echo "ok   $1: $2"
	else
		echo "FAIL $1: '$2', want '$3'"
		fails=$((fails + 1))
	fi
}

# opt <section> <option>: option or list items
opt() {
	awk -v s="$1" -v o="$2" '
		$1 == "config" { gsub(/\047/, "", $3); cur = $3 }
		cur == s && ($1 == "option" || $1 == "list") && $2 == o {
			v = $0; sub(/^[ \t]*(option|list)[ \t]+[^ \t]+[ \t]+/, "", v); gsub(/\047/, "", v)
			r = r (f ? " " : "") v; f = 1
		}
		END { print f ? r : "<unset>" }' "$W"
}

run() {
	ZMESH_UCI_CONFDIR="$C" ZMESH_DRY_RUN=1 ZMESH_LOCAL_MAC=02:00:00:00:00:01 \
	ZMESH_WIFI_WAIT_FILE="$T/run/wait" \
	ZMESH_FT_RUNTIME_JSON="$T/none" ZMESH_CLUSTER_STATE_JSON="$T/none" \
		LD_LIBRARY_PATH="${UCODE_LIB:-}" "$UCODE" "$SCRIPT" "$@" 2>"$T/err" ||
		{ echo "FAIL script exit $?"; fails=$((fails + 1)); }
}

# zmesh [raw lines...]: global section plus what is given
zmesh() {
	{
		printf "config zmesh 'global'\n\toption enabled '1'\n\toption role 'controller'\n"
		printf "\toption onboard_state 'configured'\n\toption roam_11r '0'\n\toption ssid 'Home'\n"
		printf "\toption passphrase 'pass-2g-1234'\n"
		cat
	} > "$C/zmesh"
}

mkdir -p "$C"
for r in 0:2g 1:5g; do
	printf "config wifi-device 'radio%s'\n\toption band '%s'\n\n" "${r%:*}" "${r#*:}"
	printf "config wifi-iface 'default_radio%s'\n\toption device 'radio%s'\n\toption network 'lan'\n\toption mode 'ap'\n\toption ssid 'User'\n\toption encryption 'psk2'\n\toption key 'userkey99'\n\n" "${r%:*}" "${r%:*}"
done > "$W"
cp "$W" "$T/orig"

BSS="
config bss 'bss_1'
	option enabled '1'
	option band 'both'
	option ssid 'Office'
	option key 'office-key'
	option encryption 'sae-mixed'
	option isolate '1'
	option hidden '1'

config bss 'bss_2'
	option enabled '1'
	option band '2g'
	option ssid 'Things'
	option encryption 'none'

config bss 'bss_3'
	option enabled '0'
	option band 'both'
	option ssid 'Off'
	option key 'offoffoff'

config bss 'bss_4'
	option band '5g'
	option ssid 'Short'
	option key 'short'
	option encryption 'psk2'
"
GLOB="	option iot_enabled '1'
	option iot_ssid 'Home-IoT'
	option iot_key 'iot-key-1'"

{ echo "$GLOB"; echo "$BSS"; } | zmesh
run
check "both bands" "$(opt zmesh_bss_1_radio0 ssid) $(opt zmesh_bss_1_radio1 ssid)" "Office Office"
check "network" "$(opt zmesh_bss_1_radio1 network)" lan
check "encryption, key" "$(opt zmesh_bss_1_radio0 encryption) $(opt zmesh_bss_1_radio0 key)" "sae-mixed office-key"
check "isolate, hidden" "$(opt zmesh_bss_1_radio0 isolate) $(opt zmesh_bss_1_radio0 hidden)" "1 1"
check "2.4G only" "$(opt zmesh_bss_2_radio0 ssid) $(opt zmesh_bss_2_radio1 ssid)" "Things <unset>"
check "open network has no key" "$(opt zmesh_bss_2_radio0 encryption) $(opt zmesh_bss_2_radio0 key)" "none <unset>"
check "switched off" "$(opt zmesh_bss_3_radio0 ssid)" "<unset>"
check "bad key: no AP rather than an open one" "$(opt zmesh_bss_4_radio1 ssid)" "<unset>"
check "IoT" "$(opt zmesh_iot_radio0 ssid)" Home-IoT
check "no MAC list" "$(opt zmesh_bss_1_radio0 macfilter)" "<unset>"
sum=$(md5sum < "$W")
run
check "second run changes nothing" "$(md5sum < "$W")" "$sum"

# MAC list and Wi-Fi 5 compatibility
{ echo "$GLOB"; printf "\toption wifi5_compat '1'\n\toption acl_mode 'deny'\n\tlist acl_mac '02:00:00:00:00:c1'\n\tlist acl_mac '02:00:00:00:00:c2'\n"; echo "$BSS"; } | zmesh
run
for s in zmesh_bss_1_radio1 zmesh_iot_radio0 default_radio0; do
	check "MAC list on $s" "$(opt $s macfilter) $(opt $s maclist)" "deny 02:00:00:00:00:c1 02:00:00:00:00:c2"
done
check "Wi-Fi 5: additional" "$(opt zmesh_bss_1_radio1 hostapd_bss_options)" "disable_11ax=1 disable_11be=1"
check "Wi-Fi 5: IoT" "$(opt zmesh_iot_radio0 hostapd_bss_options)" "disable_11ax=1 disable_11be=1"
check "Wi-Fi 5: main Wi-Fi as it was" "$(opt default_radio0 hostapd_bss_options)" "<unset>"
{ echo "$GLOB"; echo "$BSS"; } | zmesh
run
check "MAC list off" "$(opt zmesh_bss_1_radio1 macfilter) $(opt zmesh_bss_1_radio1 maclist) $(opt default_radio0 macfilter)" "<unset> <unset> <unset>"
check "Wi-Fi 5 off" "$(opt zmesh_iot_radio0 hostapd_bss_options)" "<unset>"

# Slots removed, Mesh off
echo "" | zmesh
run
check "removed" "$(grep -cE "zmesh_(bss|iot)_" "$W" || true)" 0
{ echo "$GLOB"; echo "$BSS"; } | zmesh
run
run --restore
check "Mesh off: as before" "$(grep -v "^$" "$W" | md5sum)" "$(grep -v "^$" "$T/orig" | md5sum)"

if [ "$fails" -ne 0 ]; then
	echo "$fails check(s) FAILED"
	exit 1
fi
echo "all sync-local-wifi extra network checks passed"
