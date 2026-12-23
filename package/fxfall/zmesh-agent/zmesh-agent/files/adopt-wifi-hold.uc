#!/usr/bin/env ucode
'use strict';
/*
 * SPDX-License-Identifier: GPL-2.0-only
 *
 * Keep the open factory-default APs off while this unit joins a master.
 *
 *   hold     switch them off, wait until netifd has done it (before the FTTR
 *            adoption puts pon into br-lan, i.e. into the master's LAN)
 *   release  drop that again; the caller applies its config and reloads
 *   check    /etc/config/wireless has changed: let go of the APs that are no
 *            longer the factory default, keep the others off
 *
 * Factory default means exactly what wifi-scripts mac80211.uc writes for a
 * radio: section default_<radio>, its options and no others, the default
 * name and no encryption. Any other AP is the user's and is not touched.
 *
 * "Off" is an uncommitted disabled='1' in /tmp/.uci, which netifd applies:
 * /etc/config/wireless stays as it is and a reboot brings the APs back.
 * HOLD lists the sections; zmesh-agent looks for it when it applies the
 * master's Wi-Fi profile. A "uci commit wireless" by hand writes it to flash
 * all the same; check takes it out again.
 */
import { cursor } from 'uci';
import { open, readfile, writefile, unlink, popen } from 'fs';

const HOLD = '/tmp/zmesh-adopt-wifi-hold';
const WAIT_MS = 8000;
const FACTORY_OPTS = [ 'device', 'network', 'mode', 'ssid', 'encryption', 'disabled' ];

/* The agent, a dead-man, the unbind and the config trigger may meet here */
function lock() {
	const f = open(`${HOLD}.lock`, 'w');
	f?.lock('x');
	return f;
}

function held_sections() {
	return filter(split(readfile(HOLD) || '', '\n'), (sec) => match(sec, /^[A-Za-z0-9_]+$/));
}

function drop(secs) {
	for (let sec in secs)
		system(`uci -q revert wireless.${sec}.disabled`);
}

/* Without the list nothing would switch them on again: false, leave them on */
function switch_off(secs) {
	const uci = cursor();

	if (!writefile(HOLD, join('\n', secs) + '\n'))
		return false;
	uci.load('wireless');
	for (let sec in secs)
		uci.set('wireless', sec, 'disabled', '1');
	uci.save('wireless');
	return true;
}

function netifd_reload() {
	system('ubus -t 5 call network reload >/dev/null 2>&1');
}

function release() {
	const l = lock();

	drop(held_sections());
	unlink(HOLD);
	l?.close();
}

/* Same rule as mac80211.uc */
function default_ssid(band) {
	let board = null;
	try {
		board = json(readfile('/etc/board.json') || 'null');
	} catch (e) {
		board = null;
	}
	const d = board?.wlan?.defaults;
	let def = null;
	if (d) {
		def = d.ssids?.[band]?.ssid ? d.ssids[band] : d.ssids?.all;
		if (!d.country && band != '2g')
			def = null;
	}
	return def?.ssid || `ZWRT-${uc(band)}`;
}

function is_factory_open(s, radio) {
	for (let opt in s)
		if (substr(opt, 0, 1) != '.' && !(opt in FACTORY_OPTS))
			return false;
	return radio?.['.type'] == 'wifi-device' && radio.band &&
	       s['.name'] == `default_${s.device}` &&
	       s.network == 'lan' && s.mode == 'ap' && s.encryption == 'none' &&
	       s.ssid == default_ssid(radio.band);
}

/* A radio that netifd is still setting up or tearing down */
function wifi_pending() {
	const p = popen('ubus -t 2 call network.wireless status 2>/dev/null', 'r');
	let st = null;
	try {
		st = json(p.read('all'));
	} catch (e) {
		st = null;
	}
	p?.close();
	if (type(st) != 'object')
		return true;
	for (let name, dev in st)
		if (dev.pending)
			return true;
	return false;
}

function hold() {
	const l = lock();
	const uci = cursor();
	const held = held_sections();

	if (!uci.load('wireless'))
		return;
	uci.foreach('wireless', 'wifi-iface', (s) => {
		if (match(s['.name'], /^[A-Za-z0-9_]+$/) && (s.disabled ?? '0') == '0' &&
		    !(s['.name'] in held) &&
		    is_factory_open(s, uci.get_all('wireless', '' + s.device)))
			push(held, s['.name']);
	});
	if (!length(held) || !switch_off(held))
		return;
	l?.close();

	netifd_reload();
	for (let t = 0; t < WAIT_MS && wifi_pending(); t += 200)
		sleep(200);
	system(`logger -t zmesh-agent "open default Wi-Fi off until the master's profile arrives: ${join(' ', held)}"`);
}

function check() {
	const l = lock();
	const held = held_sections();
	const uci = cursor();
	const off = {};
	const keep = [], gone = [], saved = [];

	if (!length(held))
		return;
	uci.load('wireless');
	for (let c in uci.changes('wireless')?.wireless)
		if (c[2] == 'disabled')
			off[c[1]] = true;
	for (let sec in held) {
		const s = uci.get_all('wireless', sec);

		push(s && is_factory_open(s, uci.get_all('wireless', '' + s.device)) ? keep : gone, sec);
		/* No longer uncommitted: this is the hold's own, now in flash */
		if (s?.disabled == '1' && !off[sec])
			push(saved, sec);
	}
	if (!length(gone) && !length(saved) && !length(filter(keep, (sec) => !off[sec])))
		return;

	drop(length(saved) ? held : gone);
	if (length(saved)) {
		const flash = cursor();

		flash.load('wireless');
		for (let sec in saved)
			flash.set('wireless', sec, 'disabled', '0');
		flash.commit('wireless');
	}
	if (!length(keep) || !switch_off(keep)) {
		drop(keep);
		unlink(HOLD);
	}
	l?.close();

	netifd_reload();
	if (length(gone))
		system(`logger -t zmesh-agent "Wi-Fi config changed, no longer held off: ${join(' ', gone)}"`);
}

switch (ARGV[0]) {
case 'hold':
	hold();
	break;
case 'release':
	release();
	break;
case 'check':
	check();
	break;
default:
	warn('Usage: adopt-wifi-hold hold|release|check\n');
	exit(1);
}
