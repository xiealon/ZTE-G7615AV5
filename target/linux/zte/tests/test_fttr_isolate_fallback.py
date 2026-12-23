#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Host test: FTTR client isolation when parts of the PPU cannot be written.

    python3 target/linux/zte/tests/test_fttr_isolate_fallback.py <patched kernel tree>

Takes the upstream path sync and the two sysfs stores out of the patched
driver, builds them with the host compiler over a small model of the PPU and
tries every combination of faults and settings. A write that succeeds must be
in force on the path the frames take, one that fails must leave the old value,
and a fault that only sends upstream to the CPU must not make it fail. Needs a
host C compiler ($CC, default cc).
"""
import os
import re
import subprocess
import sys
import tempfile

K = os.path.join(sys.argv[1], "drivers/net/ethernet/zte")


def func(path, name):
    with open(os.path.join(K, path), encoding="utf-8") as f:
        src = f.read()
    m = re.search(r"^(?:static )?\w+ %s\([^;{}]*\)\n\{.*?^\}\n" % name, src,
                  re.M | re.S)
    if not m:
        sys.exit("%s() not found in %s" % (name, path))
    return m.group(0)


HARNESS = r"""
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64;
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define lockdep_assert_held(l) ((void)(l))
struct mutex { int held; };
struct device { int unused; };
struct device_attribute { int unused; };
struct work_struct { int unused; };
static int lock_errors;
static void mutex_lock(struct mutex *m) { lock_errors += m->held++; }
static void mutex_unlock(struct mutex *m) { lock_errors += !m->held--; }

#define ZX279133_SMMU0_WORDS 4
#define ZX279133_SMMU0_CMD_WRITE 0
#define ZX279133_PPU_CORE_AGCLK 0
#define ZFP_FTTR_L2HP_WORDS 8
#define ZFP_FTTR_HP_WORDS 12
#define ZFP_FTTR_L2HP_PC 100U
#define ZFP_FTTR_HP_PC (ZFP_FTTR_L2HP_PC + ZFP_FTTR_L2HP_WORDS)
#define ZFP_X2G5_CORE_PC 0
#define ZFP_FTTR_RET_PC 0
#define ZFP_PPU_RET_INSN 1ULL
static const u64 zx279133_zfp_x2g5_core_fttr_prog[1] = { ZFP_PPU_RET_INSN };

struct zx279133_eth {
	struct mutex datapath_lock, fttr_up_lock, np_ind_lock, fttr_isolate_lock;
	struct work_struct fttr_zcam_work;
	bool companion_fttr, ppu_mcode_prepared, hardware_prepared;
	bool fttr_enabled, fttr_ndev_up, fttr_stopping;
	bool fttr_up_hw, fttr_up_gem_ok, fttr_up_hw_active;
	bool fttr_client_isolate, fttr_hairpin_en;
	bool fttr_prio_sp, fttr_prio_off, fttr_prio_hw;
	bool fttr_hp_loaded, fttr_hp_isolate, fttr_hp_prio;
	bool fttr_l2hp_hook, fttr_l2hp_armed, fttr_l2hp_stale;
	u32 fttr_tag_map_addr;
};

/* What the PPU really holds, whatever the driver thinks. */
enum { F_GEM = 1, F_LOAD = 2, F_HP = 4, F_L2HP_A = 8, F_L2HP_B = 16, F_MAP = 32, F_ALL = 64 };
#define F_CPU_ONLY (F_GEM | F_LOAD)
#define W_ISOLATE 2U
#define W_ARM 1U
static unsigned int faults;
static u64 iram[ZFP_FTTR_L2HP_WORDS + ZFP_FTTR_HP_WORDS];
static bool hw_map;
static struct zx279133_eth E;

static u32 zx279133_pps_agclk_get(struct zx279133_eth *eth, int c) { (void)eth; return (u32)c; }
static void zx279133_pps_agclk_put(struct zx279133_eth *eth, u32 g) { (void)eth; (void)g; }

static void zx279133_fttr_l2hp_build(u64 *p, bool arm, bool isolate)
{
	for (int i = 0; i < ZFP_FTTR_L2HP_WORDS; i++)
		p[i] = (arm ? W_ARM : 0) | (isolate ? W_ISOLATE : 0);
}

static void zx279133_fttr_hp_build(u64 *p, bool isolate, bool prio)
{
	memset(p, 0, ZFP_FTTR_HP_WORDS * sizeof(*p));
	p[6] = isolate ? W_ISOLATE : 0;
	p[9] = prio;
}

static int zx279133_ppu_hash_write(struct zx279133_eth *eth, u16 pc, const u64 *w)
{
	unsigned int i = pc - ZFP_FTTR_L2HP_PC;

	(void)eth;
	if (faults & (i >= ZFP_FTTR_L2HP_WORDS ? F_HP : i ? F_L2HP_B : F_L2HP_A))
		return -ETIMEDOUT;
	memcpy(&iram[i], w, 4 * sizeof(*w));
	return 0;
}

static int zx279133_smmu0_write(struct zx279133_eth *eth, u32 addr, const u32 *w, size_t n, int cmd)
{
	(void)eth; (void)addr; (void)n; (void)cmd;
	if (faults & F_MAP)
		return -ETIMEDOUT;
	hw_map = w[1] == 0x80398038U;
	return 0;
}

static int zx279133_ppu_fttr_gem_tail_arm(struct zx279133_eth *eth, bool arm)
{
	(void)eth; (void)arm;
	return faults & F_GEM ? -ESTALE : 0;
}

static int zx279133_fttr_hp_load(struct zx279133_eth *eth, bool load)
{
	if (load == eth->fttr_hp_loaded)
		return 0;
	eth->fttr_hp_loaded = load && !(faults & F_LOAD);
	eth->fttr_l2hp_armed = eth->fttr_hp_isolate = eth->fttr_hp_prio = false;
	eth->fttr_l2hp_stale = false;
	memset(iram, 0, sizeof(iram));
	return load && !eth->fttr_hp_loaded ? -ESTALE : 0;
}

static int zx279133_fttr_l2hp_hook_set(struct zx279133_eth *eth, bool hook)
{
	eth->fttr_l2hp_hook = hook;
	return 0;
}

static struct zx279133_eth *zx279133_fttr_eth_from_dev(struct device *dev) { (void)dev; return &E; }
#define CAP_NET_ADMIN 0
static bool capable(int c) { (void)c; return true; }
static int kstrtobool(const char *s, bool *v) { *v = *s == '1'; return 0; }
static void synchronize_rcu(void) { }
static int zx279133_fttr_scrub_local_macs(struct zx279133_eth *eth) { (void)eth; return 0; }
static void flush_work(struct work_struct *w) { (void)w; }
@CODE@
/* Does a frame from one slave ONU to another get dropped on its path? */
static bool isolated(void)
{
	if (!hw_map || !E.fttr_hp_loaded)
		return E.fttr_client_isolate;	/* on the CPU */
	for (int i = 0; i < ZFP_FTTR_L2HP_WORDS; i++)
		if (!(iram[i] & W_ISOLATE))
			return false;
	return iram[ZFP_FTTR_L2HP_WORDS + 6] & W_ISOLATE;
}

static int fails;
#define CHECK(c, what) do { if (!(c) && fails++ < 10) \
	printf("FAIL %s: before=0x%02x faults=0x%02x up_hw=%d prio=%d hairpin=%d start=%d write=%d ret=%d active=%d isolate=%d\n", \
	       what, before, f, up_hw, prio, hairpin, start, en, (int)ret, \
	       E.fttr_up_hw_active, E.fttr_client_isolate); } while (0)

int main(void)
{
	unsigned int cases = 0, refused = 0, cpu = 0;

	/* faults while the starting state is set up, then during the write */
	for (unsigned int before = 0; before < F_ALL; before++)
	for (unsigned int f = 0; f < F_ALL; f++)
	for (unsigned int s = 0; s < 32; s++) {
		bool up_hw = s & 1, prio = s & 2, hairpin = s & 4, start = s & 8, en = s & 16;
		ssize_t ret;

		memset(&E, 0, sizeof(E));
		memset(iram, 0, sizeof(iram));
		hw_map = false;
		E.companion_fttr = E.ppu_mcode_prepared = E.hardware_prepared = true;
		E.fttr_enabled = E.fttr_ndev_up = E.fttr_up_gem_ok = true;
		E.fttr_tag_map_addr = 1;
		E.fttr_prio_sp = E.fttr_prio_hw = prio;
		E.fttr_up_hw = up_hw;
		E.fttr_hairpin_en = hairpin;
		faults = before;
		fttr_client_isolate_store(NULL, NULL, start ? "1" : "0", 1);
		start = E.fttr_client_isolate;

		faults = f;
		ret = fttr_client_isolate_store(NULL, NULL, en ? "1" : "0", 1);
		cases++;
		if (ret == 1) {
			CHECK(E.fttr_client_isolate == en, "value not kept");
			CHECK(isolated() == en, "not in force");
		} else {
			refused++;
			CHECK(E.fttr_client_isolate == start, "old value not restored");
			CHECK(E.fttr_up_hw_active, "refused on the CPU path");
		}
		if (!(f & ~F_CPU_ONLY)) {
			CHECK(ret == 1, "refused although the CPU can filter");
			cpu += !E.fttr_up_hw_active;
		}
		ret = fttr_hairpin_store(NULL, NULL, hairpin ? "0" : "1", 1);
		CHECK(E.fttr_hairpin_en == !hairpin, "hairpin not kept");
		if (!(f & ~F_CPU_ONLY))
			CHECK(ret == 1, "hairpin refused although the CPU can filter");
		if (ret == 1)
			CHECK(E.fttr_client_isolate == isolated(), "isolation lost by hairpin");
		CHECK(!lock_errors, "locking");
	}
	printf("%u cases, %u refused, %u on the CPU path\n", cases, refused, cpu);
	if (!refused || !cpu) {
		puts("FAIL the model does not reach both outcomes");
		fails++;
	}
	return !!fails;
}
"""

code = "".join(func("zx279133-np.c", n) for n in (
    "zx279133_fttr_hp_words_sync", "zx279133_fttr_up_hw_sync_locked",
    "zx279133_fttr_up_hw_sync", "zx279133_fttr_filter_sync"))
code += "".join(func("zx279133-fttr.c", n) for n in (
    "fttr_client_isolate_store", "fttr_hairpin_store"))
with tempfile.TemporaryDirectory() as tmp:
    c, exe = os.path.join(tmp, "t.c"), os.path.join(tmp, "t")
    with open(c, "w", encoding="utf-8") as f:
        f.write(HARNESS.replace("@CODE@", code))
    subprocess.run([os.environ.get("CC", "cc"), "-std=gnu11", "-Wall", "-Wextra",
                    "-Werror", "-Wno-unused-parameter",
                    "-Wno-sign-compare", "-o", exe, c], check=True)
    rc = subprocess.run([exe]).returncode
print("FAIL" if rc else "ok")
sys.exit(rc)
