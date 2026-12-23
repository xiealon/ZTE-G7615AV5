#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Host test: SQM scheduler and FTTR pacing on the companion port.

    python3 target/linux/zte/tests/test_fttr_sqm_sched.py <patched kernel tree>

Takes the scheduler and pacing functions out of the patched driver, builds them
on register stubs with the host compiler ($CC, default cc) and runs SQM
apply/stop against FTTR on/off, fttr_prio and shapers owned by SQM.
"""
import os
import re
import subprocess
import sys
import tempfile

D = os.path.join(sys.argv[1], "drivers/net/ethernet/zte")
with open(os.path.join(D, "zx279133-qos.c"), encoding="utf-8") as f:
    qos = f.read()
with open(os.path.join(D, "zx279133-qos.h"), encoding="utf-8") as f:
    hdr = f.read()


def func(name, required=True):
    m = re.search(r"^(?:static )?(?:int|u8|bool|void) %s\([^;{}]*\)\n\{.*?^\}\n" % name,
                  qos, re.M | re.S)
    if not m and required:
        sys.exit("%s() not found" % name)
    return m.group(0) if m else ""


sched = re.search(r"^struct zx279133_scheduler_policy \{.*?^\};\n", hdr, re.M | re.S).group(0)
code = "".join(func(n, r) for n, r in (
    ("zx279133_qos_scheduler_read", True),
    ("zx279133_qos_companion_sp_mask", False),
    ("zx279133_qos_scheduler_restore", True),
    ("zx279133_qos_scheduler_release", False),
    ("zx279133_qos_mask_to_legacy_sq", True),
    ("zx279133_qos_scheduler_matches", True),
    ("zx279133_qos_scheduler_write", True),
    ("zx279133_qos_scheduler_apply", True),
    ("zx279133_qos_companion_base_mode", False),
    ("zx279133_qos_companion_sp", True),
    ("zx279133_qos_companion_pace", True),
    ("zx279133_qos_scheduler_set_mask", True),
    ("zx279133_qos_scheduler_clear", True),
))

PRE = r"""
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint8_t u8; typedef uint32_t u32; typedef uint64_t u64;
#define BIT(n) (1U << (n))
#define GENMASK(h, l) (((~0U) >> (31 - (h))) & ~((1U << (l)) - 1U))
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
#define lockdep_assert_held(l) ((void)(l))
#define mutex_lock(l) ((void)(l))
#define mutex_unlock(l) ((void)(l))
#define hweight8(x) ((unsigned int)__builtin_popcount(x))
#define __ffs(x) __builtin_ctz(x)
#define dev_warn_ratelimited(...) ((void)0)
#define ZTE_NPPT_SHAPER_PORT 8U
#define ZTE_NPPT_SHAPER_CONTROL_OWNER 1ULL
#define ZX279133_QOS_PORT_PON 6
#define ZX279133_FTTR_OMCI_QID 7U
#define ZX279133_FTTR_PRIO_QID 5U
struct zte_nppt_ssch_shaper { u32 fill, cap; bool enabled; };
struct net_device { int slot; };
struct zx279133_shaper_policy {
	struct { bool configured, applied, uncertain; u64 owner; } status;
	struct zte_nppt_ssch_shaper original;
};
"""
MID = r"""
struct zx279133_eth {
	bool zx201_tagging, hardware_prepared, ssch_prepared, companion_fttr;
	bool fttr_enabled, fttr_prio_off, fttr_omci_sp, fttr_prio_sp;
	u8 primary_xmac_index;
	int datapath_lock, *dev;
	struct {
		struct zx279133_shaper_policy policy[7][9];
		struct zx279133_scheduler_policy scheduler[7];
	} qos;
};
static const u8 zx279133_qos_ports[] = { 0, 1, 2, 3, 4, 5, 6 };
static bool experimental_sqm = true;
static u8 hw_mode[7][8];
static u32 hw_weight[7][8];
static struct zte_nppt_ssch_shaper hw_shaper[7][9];
static int fail_write = -1;

#define MODE(n, arg, p) \
static int zx279133_native_##n##_mode_get arg##_G { *v = hw_mode[p][q]; return 0; } \
static int zx279133_native_##n##_mode_set arg##_S { \
	int err = fail_write > 0 && !--fail_write; \
	if (!err) hw_mode[p][q] = v; \
	return err ? -EIO : 0; }
#define S_G (struct zx279133_eth *e, u8 p, u8 q, u8 *v)
#define S_S (struct zx279133_eth *e, u8 p, u8 q, u8 v)
#define U_G (struct zx279133_eth *e, u8 q, u8 *v)
#define U_S (struct zx279133_eth *e, u8 q, u8 v)
MODE(ssch, S, p)
MODE(usch, U, 6)
static int zx279133_native_ssch_weight_get(struct zx279133_eth *e, u8 p, u8 q, u32 *v)
{ *v = hw_weight[p][q]; return 0; }
static int zx279133_native_ssch_weight_set(struct zx279133_eth *e, u8 p, u8 q, u32 v)
{ hw_weight[p][q] = v; return 0; }
static int zx279133_native_usch_weight_get(struct zx279133_eth *e, u8 q, u32 *v)
{ *v = hw_weight[6][q]; return 0; }
static int zx279133_native_usch_weight_set(struct zx279133_eth *e, u8 q, u32 v)
{ hw_weight[6][q] = v; return 0; }
static bool zx279133_native_companion_shaper(struct zx279133_eth *e, u8 q,
					     struct zte_nppt_ssch_shaper *w)
{
	bool on = e->companion_fttr && e->fttr_enabled;

	*w = (struct zte_nppt_ssch_shaper){ .fill = 1000U + (on ? 100U + q : 0U),
					    .cap = 1U, .enabled = true };
	return true;
}
static int zx279133_qos_read(struct zx279133_eth *e, u8 p, u8 q,
			     struct zte_nppt_ssch_shaper *v)
{ *v = hw_shaper[p][q]; return 0; }
static int zx279133_qos_write(struct zx279133_eth *e, u8 p, u8 q,
			      const struct zte_nppt_ssch_shaper *v)
{ hw_shaper[p][q] = *v; return 0; }
static bool zx279133_qos_equal(const struct zte_nppt_ssch_shaper *a,
			       const struct zte_nppt_ssch_shaper *b)
{ return a->fill == b->fill && a->cap == b->cap && a->enabled == b->enabled; }
static int zx279133_qos_slot(struct zx279133_eth *e, struct net_device *d)
{ return d->slot; }
static bool zx279133_qos_recalc_qmask_locked(struct zx279133_eth *e) { return false; }
static void zx279133_flow_offload_sqm_sync(struct zx279133_eth *e, bool b) { }
static int zx279133_fttr_up_hw_sync(struct zx279133_eth *e) { return 0; }
"""
POST = r"""
static struct zx279133_eth e;
static struct net_device lan1 = { 4 }, lan2 = { 1 };
static const u32 w1[8] = { 1, 2, 3, 4, 5, 6, 7, 8 }, w2[8] = { 8, 7, 6, 5, 4, 3, 2, 1 };
static int bad;

static u8 modes(int p)
{
	u8 m = 0, q;

	for (q = 0; q < 8; q++)
		m |= hw_mode[p][q] << q;
	return m;
}
static void ck(const char *what, int got, int want)
{
	printf("%s %-58s got %d want %d\n", got == want ? "ok  " : "FAIL", what, got, want);
	bad += got != want;
}
static int set(struct net_device *d, u8 mask, const u32 *w)
{ return zx279133_qos_scheduler_set_mask(&e, d, mask, w, 1ULL); }
static int clr(struct net_device *d) { return zx279133_qos_scheduler_clear(&e, d, 1ULL); }
static void fttr(bool on) { e.fttr_enabled = on; zx279133_qos_companion_pace(&e); }
static void reset(bool on)
{
	unsigned int p, q;

	memset(&e, 0, sizeof(e));
	memset(hw_mode, 0, sizeof(hw_mode));
	memset(hw_shaper, 0, sizeof(hw_shaper));
	for (p = 0; p < 7; p++)
		for (q = 0; q < 8; q++)
			hw_weight[p][q] = 0x1000;
	e.zx201_tagging = e.hardware_prepared = e.ssch_prepared = e.companion_fttr = true;
	fail_write = -1;
	fttr(on);
}

int main(void)
{
	int i, r = 0;

	reset(true);
	ck("FTTR on: Q5 and Q7 strict", modes(4), 0xa0);
	for (i = 0; i < 6; i++) {
		r |= set(&lan1, 0, i & 1 ? w2 : w1);
		zx279133_qos_companion_pace(&e);
	}
	ck("reload with a carrier change in between", r, 0);
	ck("  Q5 and Q7 stay strict", modes(4), 0xa0);
	ck("  policy keeps the mask of SQM", e.qos.scheduler[4].strict_mask, 0);
	ck("first apply does not drop the FTTR queues", (reset(true), set(&lan1, 1, w1), modes(4)), 0xa1);
	ck("stop with FTTR on", clr(&lan1), 0);
	ck("  modes", modes(4), 0xa0);
	ck("  weights", hw_weight[4][3], 0x1000);

	reset(true); set(&lan1, 0, w1); fttr(false);
	ck("FTTR off while SQM runs: modes", modes(4), 0);
	ck("  reload", set(&lan1, 0, w2), 0);
	ck("  stop", clr(&lan1), 0);
	ck("  modes after stop", modes(4), 0);

	reset(false); set(&lan1, 0, w1); fttr(true);
	ck("FTTR on while SQM runs: modes", modes(4), 0xa0);
	ck("  reload", set(&lan1, 1, w2), 0);
	ck("  modes", modes(4), 0xa1);
	ck("  stop", clr(&lan1), 0);
	ck("  modes after stop", modes(4), 0xa0);

	reset(true); set(&lan1, 0, w1);
	e.fttr_prio_off = true; zx279133_qos_companion_pace(&e);
	ck("fttr_prio 0: reload", set(&lan1, 0, w2), 0);
	ck("  modes", modes(4), 0x80);

	reset(true); set(&lan1, 0xa0, w1); fttr(false);
	ck("strict_mask 0xa0, FTTR off: modes", modes(4), 0xa0);
	ck("  reload", set(&lan1, 0xa0, w2), 0);
	ck("  stop, modes", (clr(&lan1), modes(4)), 0);

	reset(true); set(&lan1, 0x80, w1);
	e.qos.policy[4][7].status.configured = e.qos.policy[4][7].status.applied = true;
	e.qos.policy[4][7].status.owner = 1; hw_shaper[4][7].fill = 5;
	ck("SQM shaper on Q7: reload before the pacing runs", set(&lan1, 0x80, w2), 0);
	zx279133_qos_companion_pace(&e);
	ck("  reload after it", set(&lan1, 0, w1), 0);
	ck("  Q7 is left to the policy", modes(4), 0x20);

	reset(true); set(&lan1, 0, w1); hw_mode[4][2] = 1;
	ck("foreign mode on Q2 is still refused", set(&lan1, 0, w2), -ESTALE);
	ck("  until cleared", set(&lan1, 0, w2), -EUCLEAN);
	ck("  clear", clr(&lan1), 0);
	ck("  set", set(&lan1, 0, w2), 0);
	hw_weight[4][5] = 99;
	ck("foreign weight on Q5 is still refused", set(&lan1, 0, w2), -ESTALE);

	reset(true); fail_write = 3;
	ck("write error", set(&lan1, 0, w1), -EIO);
	ck("  modes put back", modes(4), 0xa0);

	reset(true); set(&lan2, 0, w1); hw_mode[1][7] = 1;
	ck("other port: foreign mode on Q7 is refused", set(&lan2, 0, w2), -ESTALE);
	printf("%d failed\n", bad);
	return bad != 0;
}
"""

with tempfile.TemporaryDirectory() as t:
    c = os.path.join(t, "t.c")
    with open(c, "w", encoding="utf-8") as f:
        f.write(PRE + sched + MID + code + POST)
    exe = os.path.join(t, "t")
    subprocess.check_call([os.environ.get("CC", "cc"), "-Wall", "-Wno-unused-parameter",
                           "-Wno-unused-function", "-O1", "-o", exe, c])
    sys.exit(subprocess.call([exe]))
