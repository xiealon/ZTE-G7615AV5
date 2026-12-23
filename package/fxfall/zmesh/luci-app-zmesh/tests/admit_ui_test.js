// The notice of view/zmesh/overview.js for a node the join gate refuses: which
// nodes get one, that their names stay text, what the button sends.
// Run: node package/fxfall/zmesh/luci-app-zmesh/tests/admit_ui_test.js
const fs = require('fs');
const path = require('path');
const src = fs.readFileSync(path.join(__dirname, '..', 'htdocs', 'luci-static', 'resources', 'view', 'zmesh', 'overview.js'), 'utf8');
let fails = 0;
const check = (c, w) => { console.log((c ? 'PASS ' : 'FAIL ') + w); if (!c) fails++; };
String.prototype.format = function(...a) { return this.replace(/%[sd]/g, () => a.shift()); };
const E = (tag, attr, kids) => ({ tag, attr, kids });
let writable = true, modal = null, sent = null;
const api = new Proxy({
	confirmModal(title, msg, label, ok) { modal = { title, msg, label, ok }; },
	meshAction(p) { sent = p; return Promise.resolve({ ok: true }); }
}, { get: (o, k) => o[k] || (() => '') });
const view = new Function('view', 'dom', 'poll', 'ui', 'api', 'L', 'E', '_', 'window', src)(
	{ extend: o => o }, {}, {}, { addTimeLimitedNotification() {} }, api,
	{ hasViewPermission: () => writable, url: s => s }, E, s => s, {});
Object.assign(view, { refresh() {}, syncTopoWrapUi() {}, renderRoamingEngineCard: () => '', renderGlobalClientsCard: () => '' });

const walk = (n, f) => { if (Array.isArray(n)) n.forEach(k => walk(k, f)); else if (n && n.tag) { f(n); walk(n.kids, f); } };
const render = nodes => {
	const r = { btns: [], text: [], html: [] };
	walk(view.renderContent({ enabled: true, role: 'controller', nodes }, null), n => {
		if (n.tag === 'button' && n.kids === 'Allow to Join') r.btns.push(n);
		if (Array.isArray(n.kids)) r.text.push(...n.kids.filter(k => typeof k === 'string'));
		else if (typeof n.kids === 'string') r.html.push(n.kids);
	});
	return r;
};
const EVIL = '<img src=x onerror=alert(1)>', MAC = '02:00:00:00:00:81';

(async () => {
	let r = render([ { node_id: MAC, alias: EVIL, need_admit: true }, { node_id: '02:00:00:00:00:82', need_admit: false }, { node_id: '02:00:00:00:00:83' } ]);
	check(r.btns.length === 1, 'one notice, for the waiting node only');
	check(r.text.some(t => t.includes(EVIL) && t.includes(MAC)), 'the notice names the node and its MAC');
	check(!r.html.some(t => t.includes('<img')), 'a node name is never passed as HTML');
	check(r.btns[0].attr.disabled === null, 'the button is active');
	r.btns[0].attr.click();
	check(modal && modal.msg.includes(MAC) && sent === null, 'the button asks first');
	await modal.ok();
	check(sent && sent.cmd === 'admit_node' && sent.node_id === MAC, 'confirmed: admit_node for exactly this node');
	writable = false;
	check(render([ { node_id: MAC, need_admit: true } ]).btns[0].attr.disabled === 'disabled', 'read-only session: button disabled');
	check(render([]).btns.length === 0, 'nothing without nodes');
	process.exit(fails ? 1 : 0);
})();
