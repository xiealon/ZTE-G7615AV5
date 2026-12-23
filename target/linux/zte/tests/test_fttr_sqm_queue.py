#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Host test: SQM classes on the FTTR companion port.

    python3 target/linux/zte/tests/test_fttr_sqm_queue.py <patched kernel tree>

SQM numbers its classes from the top (Q0 control and voice, Q6 bulk, Q7 BT).
Takes the queue functions, the FAST response builder and the CPU frame queue
choice out of the patched driver, builds them with the host compiler and checks
every class. Needs a little-endian host with a C compiler ($CC, default cc).
"""
import os
import re
import subprocess
import sys
import tempfile

K = sys.argv[1]


def read(path):
    with open(os.path.join(K, path), encoding="utf-8") as f:
        return f.read()


def func(src, name, required=True):
    m = re.search(r"^static [^;{}]*\b%s\([^;{}]*\)\n\{.*?^\}\n" % name, src,
                  re.M | re.S)
    if not m and required:
        sys.exit("%s() not found" % name)
    return m.group(0) if m else ""


offload = read("drivers/net/ethernet/zte/zx279133-offload.c")
netdev = read("drivers/net/ethernet/zte/zx279133-netdev.c")
policy = read("drivers/net/ethernet/zte/zx279133-policy.h")
header = read("include/linux/zte_nppt_offload.h")

defines = "".join(re.findall(
    r"^#define ZX279133_(?:FAST(?:23|29)_SQM|WAN_DL_PIPE)_\w+[^\n]*\n", policy, re.M))
defines += "".join(re.findall(
    r"^#define ZTE_NPPT_(?:COMPANION_\w+_QID|ZX201_\w+_PORT)[^\n]*\n", header, re.M))
defines += "".join(re.findall(
    r"^#define ZX279133_COMPANION_\w+_QUEUE[^\n]*\n", offload, re.M))
cpu = re.search(r"companion_fttr_ndev\)\)\n\s*(qid = .*?;)", netdev, re.S)
if not cpu:
    sys.exit("CPU frame queue choice not found")

HARNESS = r"""
#include <arpa/inet.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64;
#define BIT(n) (1U << (n))
#define GENMASK(h, l) (((2U << (h)) - 1U) & ~((1U << (l)) - 1U))
#define ETH_ALEN 6
#define READ_ONCE(x) (x)
#define put_unaligned(v, p) do { __typeof__(*(p)) _v = (v); memcpy(p, &_v, sizeof(_v)); } while (0)
#define fls(x) ((x) ? 32 - __builtin_clz(x) : 0)
#define ZX279133_FAST_DATA_SIZE 32
#define ZX279133_FTTR_SSCH_QID 4U
#define ZX279133_FTTR_PRIO_QID 5U
enum { ZX279133_WANID_4IN6_DECAP = 100, ZX279133_WANID_6IN4,
       ZX279133_WANID_USER_SNAT6 = 1, ZX279133_WANID_USER_DNAT6 = 2 };
enum zx279133_flow_port { ZX279133_FLOW_PORT_NONE, ZX279133_FLOW_PORT_LAN, ZX279133_FLOW_PORT_WAN };
struct zte_nppt { bool fttr; u8 qmask; };
struct zx279133_flow_tuple { u32 src_addr, dst_addr; u16 src_port, dst_port; };
struct zx279133_flow_data {
	struct { u8 h_dest[6]; } eth;
	struct zx279133_flow_tuple tuple;
	int vlan;
	struct { u8 cm_flag; } police;
	bool police_set, police_is_trtcm, traffic_class_set, prio_explicit, companion_lan;
	u16 meter_bucket, meter_flow_id;
	u8 traffic_class, egress_queue, pon_tcont, prio_queue;
};
struct zx279133_flow_spec {
	struct zx279133_flow_data data;
	struct zx279133_flow_tuple xlate;
	u32 nat66_dip_adj;
	enum zx279133_flow_port ingress, egress;
	u16 gemport;
	u8 ip_proto, tun_4in6, nat_users;
	bool ipv6, multi_port, wan_egress_ssch, wifi_sqm_qos;
	bool sqm_dscp6_active, sqm_wan_dl_pipe, sqm_wan_dl_ecn;
};
static bool zte_nppt_companion_fttr_active(struct zte_nppt *np) { return np->fttr; }
static u8 zte_nppt_qos_default_qmask(struct zte_nppt *np) { return np->qmask; }
static void zx279133_meter_response_ext(u8 *f, u16 b, u16 i) { (void)f; (void)b; (void)i; }
static void zx279133_vlan_response(u8 *f, const int *v) { (void)f; (void)v; }
static void zx279133_put_ipv4(u8 *f, u32 a) { (void)f; (void)a; }
@CODE@
struct eth { bool fttr_prio_sp; };
static u8 cpu_queue(struct eth *eth, u8 qid)
{
	@CPU@
	return qid;
}
static int fails;
#define CHECK(c, ...) do { if (!(c)) { fails++; printf("FAIL " __VA_ARGS__); putchar('\n'); } } while (0)

static struct zx279133_flow_spec dl(u16 port, bool explicit, u8 q)
{
	struct zx279133_flow_spec s = { .ingress = ZX279133_FLOW_PORT_WAN,
		.egress = ZX279133_FLOW_PORT_LAN, .gemport = port, .ip_proto = IPPROTO_TCP,
		.multi_port = true, .sqm_dscp6_active = true, .sqm_wan_dl_pipe = true };

	s.data.prio_explicit = explicit;
	s.data.egress_queue = s.data.prio_queue = q;
	return s;
}

int main(void)
{
	struct zte_nppt np = { .fttr = true, .qmask = 0x10 };
	struct eth sp = { true }, nosp = { false };
	u8 fast[32];

	for (unsigned int q = 0; q < 8; q++) {
		struct zx279133_flow_spec s = dl(ZTE_NPPT_ZX201_FTTR_PORT, true, q);
		u8 want = q ? 4 : 5;

		/* fttr0, SQM class set */
		zx279133_fttr_flow_queue(&s);
		CHECK(s.data.egress_queue == want, "fttr0 class %u: queue %u", q, s.data.egress_queue);
		CHECK(s.data.prio_queue == q, "fttr0 class %u lost", q);
		for (int police = 0; police < 2; police++) {
			s.data.police_set = police;
			s.data.meter_flow_id = 2048;
			zx279133_fast_response_build(fast, &s, 0, 0, false, false, 0);
			CHECK((fast[28] & 7) == want, "fttr0 class %u: FAST queue %u", q, fast[28] & 7);
			CHECK(!!(fast[23] & ZX279133_FAST23_SQM_PRE_YELLOW) == (q >= 5),
			      "fttr0 class %u police %d: pre-yellow %d", q, police, !(q >= 5));
		}
		/* fttr0, hashed flow */
		s = dl(ZTE_NPPT_ZX201_FTTR_PORT, false, q);
		zx279133_fttr_flow_queue(&s);
		CHECK(s.data.egress_queue == 4, "fttr0 hashed %u: queue %u", q, s.data.egress_queue);
		zx279133_fast_response_build(fast, &s, 0, 0, false, false, 0);
		CHECK(!(fast[23] & ZX279133_FAST23_SQM_PRE_YELLOW), "fttr0 hashed %u: pre-yellow", q);
		/* lan1 with FTTR on: one queue, but the class still counts */
		s = dl(ZTE_NPPT_ZX201_LAN_PORT, true, q);
		s.data.companion_lan = true;
		s.data.egress_queue = zx279133_companion_lan_queue(&np, &s.data);
		zx279133_fttr_flow_queue(&s);
		zx279133_fast_response_build(fast, &s, 0, 0, false, false, 0);
		CHECK((fast[28] & 7) == 0, "lan1 class %u: queue %u", q, fast[28] & 7);
		CHECK(!!(fast[23] & ZX279133_FAST23_SQM_PRE_YELLOW) == (q >= 5),
		      "lan1 class %u: pre-yellow %d", q, !(q >= 5));
		/* another LAN port keeps its queue */
		s = dl(20, true, q);
		zx279133_fttr_flow_queue(&s);
		zx279133_fast_response_build(fast, &s, 0, 0, false, false, 0);
		CHECK((fast[28] & 7) == q, "port 20 class %u: queue %u", q, fast[28] & 7);
		CHECK(!!(fast[23] & ZX279133_FAST23_SQM_PRE_YELLOW) == (q >= 5),
		      "port 20 class %u: pre-yellow", q);
		/* CPU frames that carry an SQM class */
		CHECK(cpu_queue(&sp, q) == want, "CPU class %u: queue %u", q, cpu_queue(&sp, q));
		CHECK(cpu_queue(&nosp, q) == 4, "CPU class %u without Q5: queue %u", q, cpu_queue(&nosp, q));
	}
	return !!fails;
}
"""

code = defines + func(header, "zte_nppt_fttr_sqm_queue", False)
for name in ("zx279133_companion_lan_queue", "zx279133_fttr_flow_queue",
             "zx279133_fast_response_build"):
    code += func(offload, name)
rc = 0
with tempfile.TemporaryDirectory() as tmp:
    c, exe = os.path.join(tmp, "t.c"), os.path.join(tmp, "t")
    with open(c, "w", encoding="utf-8") as f:
        f.write(HARNESS.replace("@CODE@", code).replace("@CPU@", cpu.group(1)))
    subprocess.run([os.environ.get("CC", "cc"), "-std=gnu11", "-Wall", "-Wextra",
                    "-Werror", "-fno-strict-aliasing", "-o", exe, c], check=True)
    rc = subprocess.run([exe]).returncode

# Per-queue counters: SQM takes Q0..Q2 bytes as foreground load, so they must
# not be booked on the companion port queue (lan1 Q0, FTTR Q4/Q5).
for m in re.finditer(r"(?:nf_flow_sqm_scope_set_queue|stat_group_retag_prepare)\(([^;{}]*)\);",
                     offload):
    if "egress_queue" in m.group(1):
        print("FAIL counters use egress_queue: line %d" % (offload[:m.start()].count("\n") + 1))
        rc = 1
print("FAIL" if rc else "ok")
sys.exit(1 if rc else 0)
