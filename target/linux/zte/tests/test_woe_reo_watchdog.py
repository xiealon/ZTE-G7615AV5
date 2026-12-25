#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Host test: the WOE reorder watchdog tells a desynced window from an idle phone.

    python3 target/linux/zte/tests/test_woe_reo_watchdog.py <patched mt76 tree>

Takes the decision part of the mt7915e watchdog (mt76 patch 200) out of the
patched driver, builds it with the host compiler ($CC, default cc) and runs it
on a model of one TID: the NPU window, the station's SNs, the RX airtime
counter and the frames without data that the CPU sees. The idle windows are
measured ones (G7615AV5, two phones, 3 s windows, 2 unicast ARP/s wake each).
"""
import os
import re
import subprocess
import sys
import tempfile

with open(os.path.join(sys.argv[1], "mt7915/zte_woe.c"), encoding="utf-8") as f:
    src = f.read()


def take(rx, flags=re.M | re.S):
    m = re.search(rx, src, flags)
    if not m:
        sys.exit("not found: %s" % rx)
    return m.group(0) + "\n"


code = "".join(re.findall(r"^#define MT7915_WOE_REO_(?:WD_\w+|IN_STEP|SCAN_JIFFIES)\s.*\n",
                          src, re.M))
code += take(r"^struct mt7915_woe_reo_wd \{.*?^\};\n")
code += take(r"^static inline bool mt7915_woe_wd_new_drop\(.*?^\}\n")
code += take(r"^enum mt7915_woe_wd_verdict \{.*?^static bool mt7915_woe_wd_in_step\(.*?^\}\n")

PRE = r"""
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32;
#define time_after(a, b) ((long)((b) - (a)) < 0)
#define time_before(a, b) time_after(b, a)
#define min_t(t, a, b) ((t)(a) < (t)(b) ? (t)(a) : (t)(b))
#define jiffies_to_usecs(j) ((u32)((j) * (1000000UL / HZ)))
#define ieee80211_sn_less(a, b) ((((a) - (b)) & 0xfff) > 2048)
"""
MAIN = r"""
static int bad;
#define CHECK(c, ...) do { if (!(c)) { bad++; printf("FAIL HZ=%d: ", HZ); \
	printf(__VA_ARGS__); puts(""); } } while (0)

/* one TID, 1 ms steps */
static struct mt7915_woe_reo_wd wd;
static unsigned long ms, scan_ms, moved_at;
static u32 air, nodata, drops, resets;
static u16 head, sn, seen, drop_sn;
static bool have, valid, other;
static int verdict;
static unsigned long verdict_ms, phase;

static unsigned long now(void) { return 0xfffff000UL + ms * HZ / 1000; }

static void start(unsigned long ph)
{
	memset(&wd, 0, sizeof(wd));
	ms = 1; phase = ph; scan_ms = 1 + ph;
	air = 7; nodata = 3; drops = 0; resets = 0;
	head = sn = 4000; have = valid = other = false; verdict = 0;
}

static void drop(u16 s)
{
	if (mt7915_woe_wd_new_drop(have, drop_sn, s)) {
		drop_sn = s; have = true; drops++;
	}
}

/* a data frame of the station: the NPU passes the SN at its head only */
static void data(u32 us)
{
	air += us;
	if (ieee80211_sn_less(sn, head))
		drop(sn);
	else
		head = (sn + 1) & 0xfff;
	sn = (sn + 1) & 0xfff;
}

static void null(u32 us) { air += us; nodata++; }

static void scan(void)
{
	int v;

	if (!valid || seen != head) {
		seen = head; valid = true; moved_at = now(); have = false;
		mt7915_woe_wd_reset(&wd, now(), air, nodata, drops);
		return;
	}
	v = mt7915_woe_wd_judge(&wd, now(), moved_at, 3 * HZ, air, nodata,
				drops, other);
	if (v == MT7915_WOE_WD_AIR_RESET)
		resets++;
	else if (v && !verdict) {
		verdict = v; verdict_ms = ms;
	}
}

static void tick(void)
{
	if (ms >= scan_ms) {
		scan();
		/* the period plus the run time of the work */
		scan_ms = ms + 500 + ms % 13;
	}
	ms++;
}

struct win { u32 n, us; };
static const struct win idle2g[] = {
	{14, 12372}, {12, 9445}, {14, 6369}, {10, 10725},
	{14, 6956}, {12, 5033}, {12, 11059}, {12, 22634},
};
static const struct win idle5g[] = {
	{16, 2049}, {14, 1521}, {16, 1830}, {12, 1215},
	{16, 1898}, {14, 1331}, {16, 2247}, {14, 1924},
};
static const struct win worst2g[] = { {12, 22634} };

static u32 old_fires;

static void idle(const char *what, const struct win *w, int n)
{
	unsigned long p;
	u32 k;

	for (p = 0; p < 500; p += 37) {
		start(p);
		old_fires = 0;
		while (ms < 600000) {
			const struct win *c = &w[ms / 3000 % n];
			u32 step = 3000 / c->n;

			k = ms % 3000;
			if (k % step == 0 && k / step < c->n)
				null(c->us / c->n);
			if (k == 2999 && c->us >= 5000)
				old_fires++;
			tick();
		}
		CHECK(!verdict, "%s: verdict %d at %lu ms", what, verdict, verdict_ms);
	}
}

/* data every gap ms (0: per_ms frames each ms), null frames every ngap ms */
static void flow(unsigned long end, u32 gap, u32 per_ms, u32 us, u32 ngap, u32 nus)
{
	u32 i;

	for (end += ms; ms < end && !verdict; ) {
		if (gap ? ms % gap == 0 : 1)
			for (i = 0; i < (gap ? 1 : per_ms); i++)
				data(us);
		if (ngap && ms % ngap == 0)
			null(nus);
		tick();
	}
}

static void jump(u16 by) { head = (head + by) & 0xfff; }

int main(void)
{
	unsigned long p, t;
	int i;

	/* idle phones: never */
	idle("idle 2.4 GHz", idle2g, 8);
	CHECK(old_fires, "the idle windows would not have met the old limit");
	idle("idle 2.4 GHz, worst window all the time", worst2g, 1);
	idle("idle 5 GHz", idle5g, 8);

	for (p = 0; p < 500; p += 23) {
		/* issue #12: the head jumps 1652 ahead, 1/s ping, null frames */
		start(p); flow(5000, 1000, 0, 60, 0, 0); jump(1652); t = ms;
		flow(60000, 1000, 0, 60, 250, 900);
		CHECK(verdict == MT7915_WOE_WD_DROPS && verdict_ms - t <= 5500,
		      "ping behind the head: %d after %lu", verdict, verdict_ms - t);
		/* the same under load */
		start(p); flow(5000, 0, 4, 60, 0, 0); jump(2000); t = ms;
		flow(60000, 0, 1, 60, 0, 0);
		CHECK(!verdict || verdict == MT7915_WOE_WD_DROPS, "load: %d", verdict);
		start(p); flow(5000, 20, 0, 60, 0, 0); jump(1652); t = ms;
		flow(60000, 20, 0, 60, 0, 0);
		CHECK(verdict == MT7915_WOE_WD_DROPS && verdict_ms - t <= 4600,
		      "50/s behind the head: %d after %lu", verdict, verdict_ms - t);
		/* TCP in RTO backoff: 0.2 0.4 0.8 ... 12.8 s */
		start(p); flow(5000, 20, 0, 60, 0, 0); jump(1652); t = ms;
		for (i = 200; i <= 12800 && !verdict; i *= 2) {
			unsigned long e = ms + i;

			while (ms < e && !verdict)
				tick();
			data(60);
		}
		while (ms < t + 60000 && !verdict)
			tick();
		CHECK(verdict == MT7915_WOE_WD_DROPS && verdict_ms - t <= 7000,
		      "RTO: %d after %lu", verdict, verdict_ms - t);

		/* frames vanish without a trap: 50 Mbit/s, phone also sends null */
		start(p); flow(5000, 20, 0, 60, 0, 0); t = ms;
		for (; ms < t + 60000 && !verdict; ) {
			for (i = 0; i < 4; i++)
				air += 50;
			if (ms % 250 == 0)
				null(900);
			tick();
		}
		CHECK(verdict == MT7915_WOE_WD_AIRTIME && verdict_ms - t <= 11500,
		      "vanished: %d after %lu", verdict, verdict_ms - t);
		/* the same airtime is another TID's */
		start(p); other = true; flow(5000, 20, 0, 60, 0, 0);
		for (t = ms; ms < t + 60000 && !verdict; tick())
			air += 200;
		CHECK(!verdict, "other TID: %d", verdict);

		/* one unexplained window, or two, is not enough */
		start(p); flow(5000, 20, 0, 60, 0, 0);
		for (t = ms; ms < t + 60000 && !verdict; tick())
			if ((ms - t) % 12000 < 3000)
				air += 200;
		CHECK(!verdict, "single windows: %d", verdict);

		/* lost block ack: 64 duplicates in 3 ms, then idle for minutes */
		start(p); flow(5000, 20, 0, 60, 0, 0);
		for (t = ms; ms < t + 300000; tick()) {
			if (ms - t < 3)
				for (i = 0; i < 22; i++)
					drop((sn - 64 + (ms - t) * 22 + i) & 0xfff);
			if (ms % 250 == 0)
				null(900);
		}
		CHECK(!verdict, "duplicates: %d", verdict);
		/* and with 20 ms scans, as during a handover of another TID */
		start(p); flow(5000, 20, 0, 60, 0, 0);
		for (t = ms; ms < t + 10000; tick()) {
			if (ms - t < 200)
				drop((sn - 256 + (ms - t)) & 0xfff);
			if (scan_ms > ms + 20)
				scan_ms = ms + 20;
		}
		CHECK(!verdict, "duplicates, fast scans: %d", verdict);
		/* two late frames of the old window while the phone sleeps */
		start(p); flow(5000, 20, 0, 60, 0, 0);
		for (t = ms; ms < t + 60000; tick())
			if (ms - t == 5000 || ms - t == 7000)
				drop((sn - 64 + (ms - t) / 1000) & 0xfff);
		CHECK(!verdict, "two late frames: %d", verdict);
		/*
		 * The CPU holds back the trap queues. 64 duplicates of a lost
		 * block ack reach it in batches over 1.5 s, then the phone idles.
		 */
		start(p); flow(5000, 20, 0, 60, 0, 0);
		for (t = ms; ms < t + 60000; tick())
			if ((ms - t) % 100 == 0 && ms - t < 1600)
				for (i = 0; i < 4; i++)
					drop((sn - 64 + (ms - t) / 25 + i) & 0xfff);
		CHECK(!verdict, "duplicates, held back: %d", verdict);
		/* 10 s of them held back in a reset, then all at once */
		start(p); flow(5000, 20, 0, 60, 0, 0);
		for (t = ms; ms < t + 60000; tick())
			if (ms - t == 10000)
				for (i = 0; i < 64; i++)
					drop((sn - 64 + i) & 0xfff);
		CHECK(!verdict, "duplicates in one batch: %d", verdict);
		/* a real fault, its traps in batches every 700 ms */
		start(p); flow(5000, 20, 0, 60, 0, 0); jump(1652);
		for (t = ms; ms < t + 60000 && !verdict; tick())
			if ((ms - t) % 700 == 699)
				for (i = 0; i < 35; i++)
					data(60);
		CHECK(verdict == MT7915_WOE_WD_DROPS && verdict_ms - t <= 5500,
		      "fault, traps held back: %d after %lu", verdict, verdict_ms - t);
		/* one old SN again and again */
		start(p); flow(5000, 20, 0, 60, 0, 0);
		for (t = ms; ms < t + 300000; tick())
			if (ms % 700 == 0)
				drop((sn - 1) & 0xfff);
		CHECK(!verdict, "one old SN: %d", verdict);
		/* 1 % duplicates in a healthy flow */
		start(p);
		while (ms < 300000) {
			data(60);
			if (ms % 100 == 0)
				drop((sn - 2) & 0xfff);
			tick();
		}
		CHECK(!verdict, "healthy flow: %d", verdict);

		/* the airtime counter is cleared or misread */
		start(p); flow(5000, 20, 0, 60, 0, 0);
		for (t = ms; ms < t + 60000 && !verdict; tick()) {
			if ((ms - t) % 6000 == 1500)
				air = 0;
			if ((ms - t) % 6000 == 4500)
				air += 900000000;
		}
		CHECK(!verdict && resets, "counter: %d, %u resets", verdict, resets);
	}

	/* first SN after a switch: bench cases, then real faults */
	CHECK(mt7915_woe_wd_in_step(3, 3), "expected SN");
	CHECK(mt7915_woe_wd_in_step(4095, 0), "wrap");
	CHECK(mt7915_woe_wd_in_step(134, 136), "2 ahead");
	CHECK(!mt7915_woe_wd_in_step(134, 137), "3 lost frames");
	CHECK(!mt7915_woe_wd_in_step(247, 2583), "issue #12, 2583 -> 247");
	CHECK(!mt7915_woe_wd_in_step(8, 2452), "issue #12, 2452 -> 8");
	CHECK(!mt7915_woe_wd_in_step(100, 99), "behind");
	CHECK(mt7915_woe_wd_need_us(0xffffffffU) > 100000000U, "overflow");
	return !!bad;
}
"""

ok = True
with tempfile.TemporaryDirectory() as d:
    c, exe = os.path.join(d, "t.c"), os.path.join(d, "t")
    for hz in (100, 250, 1000):
        with open(c, "w", encoding="utf-8") as f:
            f.write("#define HZ %d\n" % hz + PRE + code + MAIN)
        subprocess.run([os.environ.get("CC", "cc"), "-std=gnu11", "-O2", "-Wall", "-Wextra",
                        "-Werror", "-Wno-sign-compare", "-Wno-unused-function",
                        "-o", exe, c], check=True)
        ok &= subprocess.run([exe]).returncode == 0
print("PASS" if ok else "FAIL")
sys.exit(not ok)
