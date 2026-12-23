'use strict';
/*
 * Host harness for the slave web address in luci.zte_fttr.
 * Run by tests/test_fttr_web.sh (stub with fixture paths, fake bus_call and
 * the helpers exported in global.__t).
 *
 *   ucode tests/test_fttr_web.uc <stub luci.zte_fttr> <fixture dir> <writable config dir>
 */
import { cursor } from 'uci';
import { readfile } from 'fs';

const dir = ARGV[1];
const fttr = json(readfile(`${dir}/fttr_status.json`));
global.__confdir = `${dir}/config`;
global.__fake_bus = function(obj, method) {
	return (obj == 'zte.fttr' && method == 'status') ? fttr : null;
};
global.system = function() { return 0; };

loadfile(ARGV[0])();
const t = global.__t;
let fails = 0;
function check(name, got, want) {
	if (got == want)
		print(`ok   ${name}\n`);
	else {
		print(`FAIL ${name}: got ${got} want ${want}\n`);
		fails++;
	}
}

check('la_add', t.mac_la_add('00:00:5e:00:53:10', 8), '02:00:5e:00:53:18');
check('la_add carry', t.mac_la_add('00:00:5e:ff:ff:fc', 8), '02:00:5e:00:00:04');

const uci = cursor(global.__confdir);
uci.load('zte_fttr');
let mgmt = t.mgmt_config(uci);
let so = t.slaves_of(uci, mgmt, fttr.onus);
const s = {};
for (let x in so.slaves)
	s[x.sn] = x;

check('arp-only lan', s.TSTA00000001?.lan_address, '192.0.2.47');
check('arp-only web', s.TSTA00000001?.web?.ip, '192.0.2.47');
check('arp-only path', s.TSTA00000001?.web?.path, '/cgi-bin/luci/');
check('arp-only mgmt kept', s.TSTA00000001?.mgmt_state, 'provisioned');
check('duid lan', s.TSTA00000002?.lan_address, '192.0.2.66');
check('duid source', s.TSTA00000002?.web?.source, 'lan-duid');
check('duid mgmt address', s.TSTA00000002?.address, '198.51.100.20');
check('mgmt web', s.TSTA00000003?.web?.ip, '198.51.100.30');
check('mgmt source', s.TSTA00000003?.web?.source, 'mgmt');
check('stock web', s.TSTB00000004?.web?.ip, '192.0.2.34');
check('stock path', s.TSTB00000004?.web?.path, '/');
check('hostile web', s.TSTA00000005?.web?.ip, '');
check('no-fdb web', s.TSTA00000006?.web?.ip, '192.0.2.78');

/* LAN access to the management VLAN off: no management link */
mgmt = { ...mgmt, lan_access: false };
so = t.slaves_of(uci, mgmt, fttr.onus);
for (let x in so.slaves)
	if (x.sn == 'TSTA00000003')
		check('mgmt unreachable', x.web.ip, '');

/* get_dashboard: every live ONU row carries web */
const d = t.methods.get_dashboard.call({ args: {} });
const o = {};
for (let x in d.onus)
	o[x.sn] = x;
check('dash arp-only', o.TSTA00000001?.web?.ip, '192.0.2.47');
check('dash stock', o.TSTB00000004?.web?.ip, '192.0.2.34');
check('dash stock path', o.TSTB00000004?.web?.path, '/');
check('dash mgmt', o.TSTA00000003?.web?.ip, '198.51.100.30');

/* Upstream path: what zte-fttrd reports; a config without the option is on */
check('up config default', d.config.hw_upstream, true);
check('up active', d.olt.hw_upstream_active, false);
check('up error', d.olt.hw_upstream_error, 'held');
check('up held', d.olt.hw_upstream_held, true);

/* get_mgmt_leases still lists the management leases */
const ml = t.methods.get_mgmt_leases.call({ args: {} });
check('mgmt leases', join(',', map(ml.leases, (l) => l.ip)), '198.51.100.20,198.51.100.30');
check('mgmt slaves', length(ml.slaves), 6);

/* set_global: reload_config runs only when FTTR is switched on or off */
let cmds = [];
global.system = function(c) { push(cmds, (type(c) == 'array') ? c[2] : c); return 0; };
global.__confdir = ARGV[2];
function set_global(enabled, hairpin, more) {
	cmds = [];
	const r = t.methods.set_global.call({ args: { payload: { enabled, hairpin, auto_bridge: true, ...(more || {}) } } });
	return r?.ok ? join('|', cmds) : r?.error;
}
const Q = ' >/dev/null 2>&1';
check('save, still on', set_global(true, true), `(/etc/init.d/zte-fttrd reload${Q}) &`);
check('switch off', set_global(false, true), `(/sbin/reload_config${Q}; /etc/init.d/zte-fttrd stop${Q}) &`);
check('save, still off', set_global(false, false), `(/etc/init.d/zte-fttrd stop${Q}) &`);
check('switch on', set_global(true, false), `(/sbin/reload_config${Q}; /etc/init.d/zte-fttrd reload${Q}) &`);

/* gpon_sym: kept unless sent, a change restarts zte-fttrd */
function sym_uci(v) {
	const c = cursor(global.__confdir);
	c.load('zte_fttr');
	if (v != null) {
		c.set('zte_fttr', 'global', 'gpon_sym', v);
		c.commit('zte_fttr');
	}
	return c.get('zte_fttr', 'global', 'gpon_sym');
}
function dash() { return t.methods.get_dashboard.call({ args: {} }); }
const RELOAD = `(/etc/init.d/zte-fttrd reload${Q}) &`, RESTART = `(/etc/init.d/zte-fttrd restart${Q}) &`;
check('sym unset is auto', dash().config.gpon_sym, 'auto');
check('sym not sent: reload', set_global(true, true), RELOAD);
check('sym not sent: still unset', sym_uci(), null);
check('sym on: restart', set_global(true, true, { gpon_sym: '1' }), RESTART);
check('sym on: stored', sym_uci(), '1');
check('sym on: config', dash().config.gpon_sym, '1');
check('sym on again: reload', set_global(true, true, { gpon_sym: '1' }), RELOAD);
check('sym bad value', set_global(true, true, { gpon_sym: 'yes' }), '对称 GPON 设置无效');
check('sym off: restart', set_global(true, true, { gpon_sym: '0' }), RESTART);
check('sym off: stored', sym_uci(), '0');
check('sym only: config', sym_uci('only') && dash().config.gpon_sym, 'only');
check('sym only: reload', set_global(true, true), RELOAD);
check('sym only: kept', sym_uci(), 'only');
check('sym auto kept', sym_uci('auto') && set_global(true, true) && sym_uci(), 'auto');
check('sym changed while off: stop', set_global(false, true, { gpon_sym: '1' }), `(/sbin/reload_config${Q}; /etc/init.d/zte-fttrd stop${Q}) &`);
check('sym state unknown', dash().olt.gpon_sym, null);
set_global(true, true);
fttr.hw_ready = true; fttr.gpon_sym = 'on'; fttr.gpon_sym_src = 'dt';
check('sym state on', dash().olt.gpon_sym, 'on');
check('sym state source', dash().olt.gpon_sym_src, 'dt');

print(fails ? `FAILED ${fails}\n` : 'ALL OK\n');
exit(fails ? 1 : 0);
