// Loads provision.js with stubbed LuCI classes, saves the global section and
// types into the LOID card while the page waits for zte-fttrd: the delayed
// refresh must show the new upstream path and must not touch the forms.
// Run: node package/zte/luci-app-zte-fttr/tests/provision_refresh_test.js package/zte/luci-app-zte-fttr/htdocs/luci-static/resources/view/zte-fttr/provision.js
const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8');
let fails = 0;
const check = (c, w) => { console.log((c ? 'PASS ' : 'FAIL ') + w); if (!c) fails++; };

const isNode = x => x && typeof x === 'object' && x.__node;
const text = t => ({ __node: true, text: `${t}`, attr: {}, kids: [] });
function append(node, kids) {
	(Array.isArray(kids) ? kids : [ kids ]).forEach(k => {
		if (isNode(k)) node.kids.push(k); else if (k != null && k !== '') node.kids.push(text(k));
	});
}
const E = (tag, attr, kids) => {
	attr = attr || {};
	const n = { __node: true, tag, attr, kids: [], value: attr.value, checked: attr.checked != null };
	append(n, kids);
	return n;
};
const dom = { content(node, kids) { node.kids = []; append(node, kids); } };
const all = (n, out = []) => { out.push(n); n.kids.forEach(k => all(k, out)); return out; };
const shown = n => all(n).map(x => x.text || '').join('|');

const dash = active => ({ supported: true, onus: [], config: { enabled: true, hw_upstream: true },
	olt: { hw_upstream_active: active, hw_upstream_held: !active } });
let state = dash(false), dashCalls = 0, sent = null;
const api = new Proxy({
	getDashboard: () => { dashCalls++; return state instanceof Error ? Promise.reject(state) : Promise.resolve(state); },
	getMgmtLeases: () => Promise.resolve(null),
	setGlobal: req => { sent = req; return Promise.resolve({ ok: true }); },
	pill: (tone, t) => E('span', { 'class': tone }, [ t ]),
	upstreamPath: d => d.olt.hw_upstream_active ? { tone: 'ok', text: 'PATH-NPU' } : { tone: 'warn', text: 'PATH-CPU' },
	hwGuardHeldText: () => 'HELD-TEXT'
}, { get: (t, k) => k in t ? t[k] : () => '' });
const timers = [];
const win = { setTimeout: (f, ms) => { timers.push({ f, ms }); } };
const mod = new Function('view', 'dom', 'ui', 'api', 'E', 'window', src)(
	{ extend: o => o }, dom, { addTimeLimitedNotification() {} }, api, E, win);
const settle = () => new Promise(r => setImmediate(r));

(async () => {
	const page = mod.render(await mod.load());
	check(shown(page).includes('PATH-CPU') && shown(page).includes('HELD-TEXT'), 'first render: CPU path and held banner');

	const save = all(page).find(n => n.tag === 'button' && shown(n).endsWith('保存并应用'));
	save.attr.click({ currentTarget: save });
	await settle();
	check(timers.length === 1 && timers[0].ms === 3000, 'one refresh is scheduled');

	/* the user goes on in the page that is shown now */
	const before = all(page).filter(n => [ 'input', 'select', 'button' ].includes(n.tag));
	const typed = before.filter(n => n.tag === 'input' && n.attr.type !== 'checkbox');
	check(typed.length > 3, 'found the text inputs');
	typed.forEach((n, i) => { n.value = 'typed-' + i; });

	state = dash(true);
	timers[0].f();
	await settle();
	const after = all(page).filter(n => [ 'input', 'select', 'button' ].includes(n.tag));
	check(after.length === before.length && after.every((n, i) => n === before[i]), 'the form fields are not rendered again');
	check(typed.every((n, i) => n.value === 'typed-' + i), 'the typed values are kept');
	check(shown(page).includes('PATH-NPU') && !shown(page).includes('PATH-CPU'), 'the new path is shown');
	check(!shown(page).includes('HELD-TEXT') && mod.heldSlot.hidden, 'the held banner is gone');

	/* no answer while the service restarts: keep what is shown */
	state = new Error('timeout');
	const calls = dashCalls;
	timers[0].f();
	await settle();
	check(dashCalls === calls + 1 && shown(page).includes('PATH-NPU'), 'a failed refresh changes nothing');

	/* symmetric GPON: sent only when the user changed the checkbox */
	const sym = async (cfg, olt, toggle) => {
		state = dash(true);
		Object.assign(state.config, cfg);
		Object.assign(state.olt, olt);
		const p = mod.render(await mod.load());
		const row = all(p).find(n => n.attr && n.attr['class'] === 'zfttr-row' && shown(n).includes('对称 GPON（实验性'));
		const box = all(row).find(n => n.tag === 'input');
		const was = box.checked;
		if (toggle) box.checked = !was;
		const b = all(p).find(n => n.tag === 'button' && shown(n).endsWith('保存并应用'));
		sent = null;
		b.attr.click({ currentTarget: b });
		await settle();
		return { was, disabled: box.attr.disabled != null, text: shown(row), sent };
	};
	const av5 = { urx_rx_mode: '2x', gpon_sym: 'off', gpon_sym_src: 'dt' };
	const g100 = { urx_rx_mode: '2x', gpon_sym: 'on', gpon_sym_src: 'dt' };
	let r = await sym({ gpon_sym: 'auto' }, av5, false);
	check(!r.was && !r.disabled && !('gpon_sym' in r.sent) && r.text.includes('未启用（机型默认）'), 'sym auto, default off: unchecked, not sent');
	r = await sym({ gpon_sym: 'auto' }, av5, true);
	check(r.sent.gpon_sym === '1', 'sym switched on: 1 is sent');
	r = await sym({ gpon_sym: 'auto' }, g100, false);
	check(r.was && !('gpon_sym' in r.sent) && r.text.includes('已启用（机型默认）'), 'sym auto, default on: checked, not sent');
	r = await sym({ gpon_sym: 'only' }, { urx_rx_mode: '2x', gpon_sym: 'only', gpon_sym_src: 'uci' }, false);
	check(r.was && !('gpon_sym' in r.sent), 'sym only: checked, not sent');
	r = await sym({ gpon_sym: '1' }, { urx_rx_mode: '2x', gpon_sym: 'on', gpon_sym_src: 'uci' }, true);
	check(r.sent.gpon_sym === '0', 'sym switched off: 0 is sent');
	r = await sym({ gpon_sym: 'auto' }, { urx_rx_mode: 'native', gpon_sym: 'off', gpon_sym_src: 'dt' }, false);
	check(r.disabled && r.text.includes('原生 1.244G') && !('gpon_sym' in r.sent), 'sym on a native receiver: disabled with the reason');

	console.log(fails + ' failure(s)');
	process.exit(fails ? 1 : 0);
})();
