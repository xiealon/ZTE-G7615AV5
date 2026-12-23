'use strict';
/*
 * Host harness for need_admit / admit_node in luci.zmesh. Run by
 * tests/test_admit.sh.
 *
 *   ucode tests/test_admit.uc <luci.zmesh stub> <dir>
 */
import { cursor } from 'uci';
import { readfile, writefile } from 'fs';

const D = ARGV[1];
const m = loadfile(ARGV[0])()['luci.zmesh'];
let fails = 0;

function check(c, what) {
	print((c ? 'ok    ' : 'FAIL  ') + what + '\n');
	if (!c) fails++;
}

function admit(node, reply) {
	writefile(D + '/ctl.args', '');
	writefile(D + '/ctl.reply', reply);
	return m.mesh_action.call({ args: { payload: { cmd: 'admit_node', node_id: node } } });
}

function sent() {
	return index(readfile(D + '/ctl.args') || '', 'node-action') >= 0;
}

const N = '02:00:00:00:00:81';
let r = admit(uc(N), `{"result":{"ok":true,"al_mac":"${N}","action":"admit","error":""}}`);
check(r.ok === true && r.node_id == N, 'admit: ok');
check(index(readfile(D + '/ctl.args'), `node-action ${N} admit`) >= 0, 'admit: zmesh-ctl node-action <mac> admit');
r = admit(N, '{"result":{"ok":false,"error":"node not found"}}');
check(r.ok === false && length(r.error) > 0, 'admit: refused by zmeshd, not reported as done');
r = admit(N, '{"result":{"ok":false,"error":"node cannot be admitted"}}');
check(r.ok === false && length(r.error) > 0, 'admit: other refusals too');
for (let bad in [ '', 'x', N + ';reboot', '02:00:00:00:00' ]) {
	r = admit(bad, '{"result":{"ok":true}}');
	check(r.ok === false && !sent(), `admit: "${bad}" is not passed on`);
}

const topo = global.__topo(cursor(), { bridge: 'none' }, { al_mac: '02:00:00:00:00:01' }, [
	{ al_mac: N, proto_id: 'zmesh_ext', online: true, need_admit: true },
	{ al_mac: '02:00:00:00:00:82', proto_id: 'zmesh_ext', online: true, need_admit: false },
	{ al_mac: '02:00:00:00:00:83', proto_id: 'zmesh_ext', online: true }
], 'disabled', []);
const by = {};
for (let n in topo.nodes)
	by[n.node_id] = n.need_admit;
check(by[N] === true, 'dashboard: need_admit passed on');
check(by['02:00:00:00:00:82'] === false && by['02:00:00:00:00:83'] === false, 'dashboard: false, and false from an older zmeshd');

exit(fails ? 1 : 0);
