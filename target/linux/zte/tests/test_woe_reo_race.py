#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Host test: the WOE reorder work against station removal and DELBA.

    python3 target/linux/zte/tests/test_woe_reo_race.py <patched mt76 tree>

Builds the reorder state machine of the patched mt7915e driver (mt76 patch 200)
with the host compiler ($CC, default cc) and stub locks. A hook in
spin_lock_bh() runs the other side at the moment it would win the lock.
"""
import os
import re
import subprocess
import sys
import tempfile

with open(os.path.join(sys.argv[1], "mt7915/zte_woe.c"), encoding="utf-8") as f:
    src = f.read()


def take(rx):
    m = re.search(rx, src, re.M | re.S)
    if not m:
        sys.exit("not found: %s" % rx)
    return m.group(0) + "\n"


PRE = r"""
#define _GNU_SOURCE
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64;
#define HZ 1000
#define __rcu
static unsigned long jiffies = 100000;
#define time_after(a, b) ((long)((b) - (a)) < 0)
#define time_before(a, b) time_after(b, a)
#define min_t(t, a, b) ((t)(a) < (t)(b) ? (t)(a) : (t)(b))
#define max_t(t, a, b) ((t)(a) > (t)(b) ? (t)(a) : (t)(b))
#define jiffies_to_usecs(j) ((u32)((j) * 1000))
#define jiffies_to_msecs(j) ((u32)(j))
#define msecs_to_jiffies(j) ((unsigned long)(j))
#define ieee80211_sn_less(a, b) ((((a) - (b)) & 0xfff) > 2048)
#define ieee80211_sn_inc(a) (((a) + 1) & 0xfff)
#define ieee80211_sn_sub(a, b) (((a) - (b)) & 0xfff)
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
#define smp_load_acquire(p) (*(p))
#define smp_store_release(p, v) (*(p) = (v))
#define BIT(n) (1UL << (n))
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define container_of(p, t, m) ((t *)((char *)(p) - offsetof(t, m)))
#define rcu_dereference(p) (p)
#define rcu_access_pointer(p) (p)
#define rcu_read_lock() (rcu++)
#define rcu_read_unlock() (rcu--)
#define cond_resched() ((void)0)
#define dev_info_ratelimited(d, ...) ((void)(d))
typedef struct { long v; } atomic_long_t;
typedef struct { int v; } atomic_t;
#define atomic_long_inc(a) ((a)->v++)
#define atomic_set(a, x) ((a)->v = (x))
#define ETH_ALEN 6
#define MT7916_WTBL_SIZE 544
#define MT7915_ZTE_WOE_BA_TIDS 8U
#define LONGS(n) (((n) + 63) / 64)
#define set_bit(n, p) ((p)[(n) / 64] |= 1UL << ((n) % 64))
#define clear_bit(n, p) ((p)[(n) / 64] &= ~(1UL << ((n) % 64)))
#define test_bit(n, p) (!!((p)[(n) / 64] & (1UL << ((n) % 64))))
#define test_and_set_bit(n, p) ({ bool o_ = test_bit(n, p); set_bit(n, p); o_; })
#define for_each_set_bit_from(i, p, n) for (; (i) < (n); (i)++) if (test_bit(i, p))
struct work_struct { int x; };
struct delayed_work { struct work_struct work; };
#define to_delayed_work(w) container_of(w, struct delayed_work, work)
#define system_percpu_wq NULL
#define queue_delayed_work(...) ((void)0)

static int rcu, bad;
#define CHECK(c, ...) do { if (!(c)) { bad++; printf("FAIL: "); \
	printf(__VA_ARGS__); puts(""); } } while (0)

typedef struct { int held; bool hooked; } spinlock_t;
struct mutex { int held; };
static void (*hook)(void), (*unlock_hook)(void), (*bar_hook)(void);
static void spin_lock_bh(spinlock_t *l)
{
	void (*h)(void) = l->hooked ? hook : NULL;

	if (h) {
		hook = NULL;
		h();
	}
	if (l->held++) {
		puts("FAIL: deadlock");
		exit(1);
	}
}
#define spin_unlock_bh(l) ((l)->held--)
#define spin_lock_irqsave(l, f) ((void)(f = 0), (l)->held++)
#define spin_unlock_irqrestore(l, f) ((void)(f), (l)->held--)
#define mutex_lock(m) ((m)->held++)
#define mutex_unlock(m) do { void (*h_)(void) = unlock_hook; (m)->held--; \
	unlock_hook = NULL; if (h_) h_(); } while (0)
#define bitmap_zero(p, n) memset(p, 0, LONGS(n) * 8)
#define lockdep_assert_held(m) CHECK((m)->held, "%s without the mutex", __func__)

struct mt76_rx_tid {
	spinlock_t lock;
	u16 head, size;
	u8 nframes, started:1, stopped:1, zte_lazy_start:1;
};
struct mt76_wcid { u8 sta; struct mt76_rx_tid *aggr[16]; };
struct mt76_dev {
	void *dev;
	struct mutex mutex;
	struct mt7915_zte_woe_ctx *woe;
	struct mt76_wcid *wcid[MT7916_WTBL_SIZE];
};
struct mt7915_dev { struct mt76_dev mt76; };
struct net_device { int vport; };
struct ieee80211_vif { struct net_device ndev; };
#define mt7915_woe_vif_ndev(v) (&(v)->ndev)
#define zte_wifi_get_vport(n) ((n)->vport)
#define zte_wltbl_sta_update(...) ((void)0)
#define mt7915_mac_wtbl_lmac_addr(...) 0
#define mt76_rr(...) air
#define smp_wmb() wmb()
#define mt7915_woe_tid_lmac_q(t) (t)
"""
CTX = r"""
struct mt7915_zte_woe_ctx {
	struct mt7915_dev *dev;
	bool active, reorder_ready;
	unsigned long sta_valid[LONGS(MT7916_WTBL_SIZE)];
	unsigned long sta_ack_pending[LONGS(MT7916_WTBL_SIZE)];
	unsigned long sta_poll_next[MT7916_WTBL_SIZE], rx_rate_next[MT7916_WTBL_SIZE];
	unsigned long sta_active_next[MT7916_WTBL_SIZE], sta_last_ack_next[MT7916_WTBL_SIZE];
	u32 sta_aql_ewma_kbps[MT7916_WTBL_SIZE], sta_aql_hw_kbps[MT7916_WTBL_SIZE];
	u8 sta_vport[MT7916_WTBL_SIZE];
	unsigned long ba_keepalive_next[MT7916_WTBL_SIZE];
	atomic_t ba_burst_pkts[MT7916_WTBL_SIZE];
	unsigned long ba_start_next[MT7916_WTBL_SIZE][8];
	unsigned long ba_active_tids[LONGS(MT7916_WTBL_SIZE * 8)];
	unsigned long ba_downgrade_pending[LONGS(MT7916_WTBL_SIZE * 8)];
	unsigned long ba_downgrading[LONGS(MT7916_WTBL_SIZE * 8)];
	unsigned long rx_held_at;
	spinlock_t ba_owner_lock;
	u16 ba_gen[MT7916_WTBL_SIZE][8];
	u8 hw_rx_ba_mask[MT7916_WTBL_SIZE], sw_rx_ba_mask[MT7916_WTBL_SIZE];
	struct mt7915_woe_reo *reo;
	struct delayed_work reo_work;
};
static bool zte_woe_reorder_heal = true;
static u32 zte_woe_sw_hold_s = 30, zte_woe_desync_ms = 3000;

static struct mt7915_dev dev;
static struct mt7915_zte_woe_ctx ctx;
static int query_ret, deletes, bars, setups;
static u16 query_ssn;
static u32 air;
static int covered;
/* the 0x63 exemption of the flag 9 downgrade ends only behind this barrier */
static void wmb(void)
{
	if (test_bit(5 * 8, ctx.ba_downgrading) && ctx.sw_rx_ba_mask[5])
		covered++;
}

static bool mt7915_woe_ba_reset_blocked(struct mt7915_dev *d,
					struct mt7915_zte_woe_ctx *c)
{
	return !d || !c->active;
}
static int zte_woe_ba_query(u16 w, u8 v, u8 t, int *baid, u16 *ssn)
{
	*baid = query_ret == -ENOENT ? -1 : 3;
	*ssn = query_ssn;
	return query_ret;
}
static int zte_woe_ba_alloc_and_setup(u16 w, u8 v, u8 t, u16 win, u16 ssn, u8 m)
{
	return setups++, 3;
}
static void zte_woe_ba_delete(u16 w, u8 v, u8 t) { deletes++; }
static void zte_woe_ba_bar_ssn_update(u16 w, u8 v, u8 t, u16 ssn)
{
	bars++;
	CHECK(!dev.mt76.mutex.held && !rcu && !ctx.reo->lock.held,
	      "BAR SSN polls the NPU with a lock held");
	if (bar_hook)
		bar_hook();
}
"""
MAIN = r"""
#define W 5
#define T 0
static struct mt76_rx_tid rtid;
static struct mt76_wcid wcid;
static struct ieee80211_vif vif = { { 17 } };
static struct mt7915_woe_reo_tid *st;
static unsigned int n;

static void setup(bool hw)
{
	bool more;

	memset(&rtid, 0, sizeof(rtid));
	memset(&wcid, 0, sizeof(wcid));
	free(ctx.reo);
	memset(&ctx, 0, sizeof(ctx));
	ctx.reo = calloc(1, sizeof(*ctx.reo));
	ctx.reo->lock.hooked = true;
	ctx.dev = &dev;
	ctx.active = ctx.reorder_ready = true;
	dev.mt76.woe = &ctx;
	dev.mt76.wcid[W] = &wcid;
	rtid.size = 64;
	wcid.sta = 1;
	wcid.aggr[T] = &rtid;
	set_bit(W, ctx.sta_valid);
	ctx.sta_vport[W] = 17;
	(hw ? ctx.hw_rx_ba_mask : ctx.sw_rx_ba_mask)[W] = BIT(T);
	st = &ctx.reo->tid[W * 8 + T];
	deletes = bars = setups = covered = 0;
	hook = unlock_hook = bar_hook = NULL;
	n = mt7915_woe_reo_collect(&ctx, &more);
	CHECK(n == 1, "%u jobs", n);
	ctx.reo->job[0].ret = -ENOENT;
}

static void act(void)
{
	dev.mt76.mutex.held++;
	mt7915_woe_reo_act(&ctx, n);
	dev.mt76.mutex.held--;
}

static void lose_aggr(void) { wcid.aggr[T] = NULL; }
static void sta_gone(void) { mt7915_zte_woe_sta_update(&dev, &vif, W, NULL, false); }

static void delba(void) { mt7915_zte_woe_ba_stop(&dev, &vif, W, T); }
static void fallback(void)
{
	ctx.active = false;
	fallback_owner(&ctx);
}

/* a SETUP that is programmed, 10 frames behind mt76 */
static void setup_returning(void)
{
	setup(false);
	st->sw_since = st->pending_at = jiffies;
	st->pending = 1;
	st->pending_ssn = 100;
	rtid.head = 110;
	query_ret = 0;
	query_ssn = 100;
}

static void clean(const char *what)
{
	CHECK(!ctx.hw_rx_ba_mask[W] && !ctx.sw_rx_ba_mask[W], "%s: owner bit left (hw %x sw %x)",
	      what, ctx.hw_rx_ba_mask[W], ctx.sw_rx_ba_mask[W]);
	CHECK(!st->sw_since && !st->pending, "%s: TID state left", what);
	CHECK(!test_bit(W * 8 + T, ctx.ba_downgrading), "%s: ba_downgrading left", what);
	CHECK(!ctx.reo->lock.held && !ctx.ba_owner_lock.held && !rcu, "%s: lock left", what);
}

/* a flag 9 trap has come, its work has not run yet */
static void flag9(void)
{
	set_bit(W * 8 + T, ctx.ba_downgrading);
	set_bit(W * 8 + T, ctx.ba_downgrade_pending);
}

/* 20 s of airtime while the head stands still and no frame is seen */
static void airtime(bool held)
{
	int i;

	setup(true);
	query_ret = 0;
	query_ssn = 100;
	for (i = 0; i < 40 && !st->sw_since; i++) {
		jiffies += 500;
		air += 10000;
		if (held && i % 5 == 0)
			ctx.rx_held_at = jiffies;
		mt7915_woe_reo_work(&ctx.reo_work.work);
	}
}

int main(int argc, char **argv)
{
	u32 gen;

	/* one case per process: a NULL dereference must not hide the others */
	switch (atoi(argv[1])) {
	case 0:	/* the session vanishes while the job waits for reo->lock */
		setup(true);
		gen = st->gen;
		hook = lose_aggr;
		act();
		CHECK(st->gen == gen && !deletes, "acted on a TID without session");
		CHECK(!ctx.reo->lock.held, "lock left");
		break;
	case 1:	/* control: the same job acts when nothing happens */
		setup(true);
		act();
		CHECK(ctx.sw_rx_ba_mask[W] == BIT(T) && !ctx.hw_rx_ba_mask[W] &&
		      st->reason == MT7915_WOE_REO_ORPHAN && rtid.zte_lazy_start,
		      "orphan not moved to SW");
		break;
	case 2:	/* the job gets reo->lock in the middle of a station removal */
		setup(false);
		hook = act;
		sta_gone();
		clean("job inside station removal");
		break;
	case 3:	/* the station goes while the job waits for the lock */
		setup(false);
		hook = sta_gone;
		act();
		clean("station removal before the job");
		break;
	case 4:	/* flag 9 work notes its downgrade after DELBA */
		setup(false);
		mt7915_zte_woe_ba_stop(&dev, &vif, W, T);
		mt7915_woe_reo_note_sw(&ctx, W, T, MT7915_WOE_REO_FLAG);
		clean("late flag 9 note");
		break;
	case 5:	/* DELBA with a SETUP on its way */
		setup(false);
		st->pending = 1;
		mt7915_zte_woe_ba_stop(&dev, &vif, W, T);
		clean("DELBA while pending");
		CHECK(deletes == 1, "BAID of a pending SETUP leaked");
		break;
	case 6:	/* DELBA after a full reset has cleared the owner bits */
		setup(true);
		ctx.hw_rx_ba_mask[W] = 0;
		mt7915_zte_woe_ba_stop(&dev, &vif, W, T);
		CHECK(deletes == 1, "BAID from before a full reset leaked");
		break;
	case 7:	/* last phase of SW->HW with a BAR SSN */
		setup_returning();
		mt7915_woe_reo_work(&ctx.reo_work.work);
		CHECK(bars == 1 && ctx.hw_rx_ba_mask[W] == BIT(T) &&
		      !ctx.sw_rx_ba_mask[W] && !st->pending && !st->sw_since,
		      "return to HW not finished");
		CHECK(!dev.mt76.mutex.held && !rcu, "lock left");
		break;
	case 8:	/* DELBA before the BAR SSN: it must not reach the next session */
		setup_returning();
		unlock_hook = delba;
		mt7915_woe_reo_work(&ctx.reo_work.work);
		CHECK(!bars, "BAR SSN of a session that has ended");
		clean("DELBA before the BAR SSN");
		break;
	case 9:	/* software fallback during the BAR SSN */
		setup_returning();
		bar_hook = fallback;
		mt7915_woe_reo_work(&ctx.reo_work.work);
		CHECK(bars == 1, "no BAR SSN");
		clean("fallback during the BAR SSN");
		break;
	case 10: /* the watchdog moves a TID that waits for the flag 9 work */
		setup(true);
		flag9();
		act();
		CHECK(ctx.sw_rx_ba_mask[W] == BIT(T), "not moved to SW");
		CHECK(!test_bit(W * 8 + T, ctx.ba_downgrade_pending) &&
		      !test_bit(W * 8 + T, ctx.ba_downgrading),
		      "0x63 exemption stays for good");
		CHECK(covered == 1, "0x63 exemption ends before mt76 owns the TID");
		break;
	case 11: /* back in the NPU: frames of the 0x63 path may still come */
		setup_returning();
		flag9();
		mt7915_woe_reo_work(&ctx.reo_work.work);
		CHECK(ctx.hw_rx_ba_mask[W] == BIT(T) &&
		      !test_bit(W * 8 + T, ctx.ba_downgrading), "return to HW");
		CHECK(mt7915_woe_reo_late_sw(&ctx, W, T), "late frames not exempt");
		jiffies += 2 * HZ;
		CHECK(!mt7915_woe_reo_late_sw(&ctx, W, T), "exempt for good");
		jiffies -= 2 * HZ;
		delba();
		CHECK(!mt7915_woe_reo_late_sw(&ctx, W, T), "exempt after DELBA");
		break;
	case 12: /* station removal, DELBA and fallback with a flag 9 pending */
		setup(true);
		flag9();
		sta_gone();
		clean("station removal, flag 9");
		setup(true);
		flag9();
		delba();
		clean("DELBA, flag 9");
		setup(true);
		flag9();
		fallback();
		clean("fallback, flag 9");
		break;
	case 13: /* airtime without a frame is a fault ... */
		airtime(false);
		CHECK(st->reason == MT7915_WOE_REO_AIRTIME, "no airtime verdict");
		break;
	case 14: /* ... but not while the CPU holds back the trap queues */
		airtime(true);
		CHECK(!st->sw_since, "airtime verdict while the queues are held back");
		break;
	}
	return !!bad;
}
"""
CASES = 15

code = PRE
code += "".join(re.findall(r"^#define MT7915_WOE_REO_\w+\s(?:[^\n]*\\\n)*[^\n]*\n", src, re.M))
code += take(r"^enum mt7915_woe_reo_reason \{.*?^\};\n")
code += take(r"^static const char \* const mt7915_woe_reo_reason_str\[\].*?^\};\n")
code += take(r"^struct mt7915_woe_reo_wd \{.*?^\};\n")
code += take(r"^enum mt7915_woe_reo_probe \{.*?^\};\n")
code += take(r"^struct mt7915_woe_reo_tid \{.*?^\};\n")
code += take(r"^struct mt7915_woe_reo_job \{.*?^\};\n")
code += take(r"^struct mt7915_woe_reo \{.*?^\};\n")
code += take(r"^static inline unsigned long mt7915_woe_reo_now\(.*?^\}\n")
code += take(r"^static inline bool mt7915_woe_reo_recent\(.*?^\}\n")
code += CTX
code += take(r"^static bool mt7915_woe_reo_late_sw\(.*?^\}\n")
code += take(r"^static void mt7915_woe_clear_sta_ba_tracking\(.*?^\}\n")
code += take(r"^enum mt7915_woe_wd_verdict \{.*?(?=^/\* mac80211 VIF / STA / BA control-plane hooks \*/)")
m = re.search(r"cancel_delayed_work\(&ctx->reo_work\);\n\n(\t\{\n.*?^\t\}\n)",
              take(r"^static void mt7915_zte_woe_trip_sw_fallback\(.*?^\}\n"), re.M | re.S)
code += "static void fallback_owner(struct mt7915_zte_woe_ctx *ctx)\n{\n%s}\n" % m.group(1)
code += take(r"^void mt7915_zte_woe_sta_update\(.*?^\}\n")
code += take(r"^void mt7915_zte_woe_ba_stop\(.*?^\}\n")
code += MAIN

with tempfile.TemporaryDirectory() as tmp:
    c, exe = os.path.join(tmp, "t.c"), os.path.join(tmp, "t")
    with open(c, "w", encoding="utf-8") as f:
        f.write(code)
    subprocess.run([os.environ.get("CC", "cc"), "-O1", "-Wall", "-Wno-unused-function",
                    "-Wno-unused-variable", "-Wno-unused-but-set-variable", "-Wno-unused-value",
                    "-o", exe, c], check=True)
    bad = 0
    for i in range(CASES):
        r = subprocess.run([exe, str(i)], capture_output=True, text=True)
        if r.returncode:
            bad += 1
            print("case %d: %s" % (i, r.stdout.strip() or "killed by signal %d" % -r.returncode))
sys.exit("%d of %d cases failed" % (bad, CASES) if bad else print("ok, %d cases" % CASES))
