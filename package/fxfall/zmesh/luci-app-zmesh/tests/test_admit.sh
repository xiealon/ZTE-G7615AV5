#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
#
# Host test: a node the join gate refuses in luci.zmesh (need_admit in the
# dashboard nodes, mesh_action admit_node) against a fake zmesh-ctl.
#
#   UCODE=/path/to/ucode [UCODE_LIB=/path/to/lib] sh tests/test_admit.sh
#
# Needs a host ucode with the uci and fs modules; the ubus import is replaced.

set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
RPC="${RPC:-$HERE/../root/usr/share/rpcd/ucode/luci.zmesh}"
UCODE="${UCODE:-ucode}"
T="$(mktemp -d)"
trap 'rm -rf "$T"' EXIT
: > "$T/sock"
cat > "$T/zmesh-ctl" <<EOS
#!/bin/sh
echo "\$*" >> "$T/ctl.args"
case "\$*" in *node-action*) cat "$T/ctl.reply";; *) echo '{"result":{}}';; esac
EOS
chmod +x "$T/zmesh-ctl"
sed -e "s|^import { connect } from 'ubus';|const connect = function() { return { list: function() { return []; }, call: function() { return null; } }; };|" \
    -e "s|^const CTL_BIN = .*|const CTL_BIN = '$T/zmesh-ctl';|" \
    -e "s|^const SOCK_PATH = .*|const SOCK_PATH = '$T/sock';|" \
    -e "s|^function mesh_cfg_enabled() {|&\n\treturn true;|" \
    -e "s|^return { 'luci.zmesh': methods };|global.__topo = build_topology_nodes;\n&|" \
    "$RPC" > "$T/luci.zmesh"
grep -q "global.__topo" "$T/luci.zmesh" || { echo "FAIL stub: export not inserted"; exit 1; }
LD_LIBRARY_PATH="${UCODE_LIB:-}" "$UCODE" "$HERE/test_admit.uc" "$T/luci.zmesh" "$T"
