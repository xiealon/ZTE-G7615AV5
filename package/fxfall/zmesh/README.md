# ZMesh — 硬件无关模块化 Wi-Fi Mesh 控制端与 LuCI 25.12 界面

[![License: GPL-2.0-only](https://img.shields.io/badge/License-GPL--2.0--only-blue.svg)](LICENSE)
[![OpenWrt 25.12](https://img.shields.io/badge/OpenWrt-25.12-00B5E2.svg)](https://openwrt.org/)
[![C11 POSIX](https://img.shields.io/badge/C-POSIX%20C11-555555.svg)](#架构设计)

**ZMesh** 是一套完全脱离特定芯片、NPU 与厂商固件依赖的纯 POSIX C11 异构 Wi-Fi Mesh 控制平面与 OpenWrt 25.12 LuCI 插件。

通过将控制端拆分为 **主控守护进程 (`zmeshd`)** 与 **可裁剪混合协议翻译引擎 (`zmeshd-ir`)**，ZMesh 支持直接以原厂/零注入协议纳管多品牌 EasyMesh、OEM、QWRT/OpenWrt 及华硕 AiMesh 路由器，并允许按实际组网需求自由裁剪编入或动态加载（`.so`）协议模块。

---

## ZMesh 开源生态仓库

| 仓库 | 定位与职责 | 状态 |
| :--- | :--- | :--- |
| **[fxfall/zmesh](https://github.com/fxfall/zmesh)**（本仓库） | **控制端 + OpenWrt 25.12 LuCI**：包含 `zmeshd`、`zmeshd-ir`（7 个可裁剪静态/动态协议模块）、`zmesh-ctl` 与 `luci-app-zmesh`。 | 核心可用 / v1.1.0 |
| **[fxfall/zmesh-agent](https://github.com/fxfall/zmesh-agent)** | **受控端微代理底座**：面向无法走原厂/零注入协议的封闭路由器，经 SSH 部署后原生输出标准 EasyMesh R2 + WSC M1–M2，对接 `zmeshd` 时自动升级 `ZMesh-Ext v1`。 | 协议底座与 `qwrt` 统一兼容层就绪 |
| **[fxfall/zmesh-prplmesh](https://github.com/fxfall/zmesh-prplmesh)** | **原版 OpenWrt EasyMesh R2 Feed**：面向标准 OpenWrt 设备的 `prplMesh` 打包与辅助脚本基线。 | 已开源 |

---

## 功能矩阵与开发状态

| 能力模块 | 状态 | 说明 |
| :--- | :---: | :--- |
| `zmeshd` 控制平面守护进程 | ✅ 可用 | 纯 POSIX C11，零 `ubus`/`uci`/NPU 硬编码；Linux `AF_PACKET` + 内核动态 BPF 过滤（`0x893A`/`0x88CC` 等已加载模块注册的 EtherType）、内存凭据保险箱、1 小时解绑墓碑表、Unix Socket JSON-RPC 2.0 |
| `zmeshd-ir` 混合模块化翻译器 | ✅ 可用 | 支持 **静态裁剪内置 + 运行时 `dlopen` `.so` + 声明式 JSON 机型 Profile** 三级扩展；零依赖 `zmesh-agent` |
| WFA EasyMesh R1–R3+ & WSC 2.0 M1–M2 | ✅ 可用 | 完整 IEEE 1905.1a CMDU 编解码、AP-Autoconfiguration、RFC 3526 DH-1536 + AES-128-CBC + Authenticator WSC M1–M2 自动配网、802.11v Client Steering (`0x8014`) |
| 多厂商原厂 L2 协议模块 | ✅ 可用 | `easymesh`、`tplink_tpds` (`00:0A:EB`)、`zte_oem` (`00:19:C6`)、`zml2` 均支持按需裁剪或独立 `.so` 安装 |
| **零注入 QWRT / OpenWrt 模块 (`owrt_ubus`)** | ✅ 可用 | 无需向对端固件塞入任何二进制：基于 `0x88CC` LLDP 自动发现 + `uhttpd-mod-ubus` (`POST /ubus` JSON-RPC 2.0)，支持 QCA `qcawificfg80211` / MTK `mtwifi` / `nl80211` 射频与终端遥测、`uci.apply(rollback=true, timeout=30)` + `uci.confirm` 二阶段防失联无线同步及 `hostapd` / `hostapd_cli` 802.11v BTM 漫游引导 |
| **零注入 QMesh / 华硕 AiMesh 模块 (`aimesh`)** | ✅ 可用 | 无需修改对端固件：原生实现 `0x88CC` (`OUI F8:32:E4`) LLDP + `UDP 9999` 512B `asusdiscovery` + `TCP/UDP 7788` `cfg_mnt` 12B TLV + 零外部依赖 RSA-2048/AES-256-ECB/SHA256 握手，支持 QWRT `R26.12.20+` QMesh Node 与原厂华硕 AiMesh 子节点加密配网、无线同步、终端列表、`RAST` 802.11v 漫游引导、面板灯与远程重启/解绑 |
| 通用漫游硬件加速钩子 (`roam.d`) | ✅ 可用 | 漫游切换时自动触发 `/usr/libexec/zmesh/hooks.d/roam.d/*`，默认内置标准 `bridge fdb del`，外部平台可无侵入挂载加速脚本 |
| `luci-app-zmesh` (OpenWrt 25.12) | ✅ 可用 | 面向 OpenWrt 25.12 的管理界面（动态展示 7 个模块加载状态、零注入节点纳管与 ubus 重认证弹窗、标准英文源文案 + `po/zh_Hans/zmesh.po` 国际化）与 `ucode` `rpcd` 后端 |
| `zmesh-ctl` CLI & 可选 UDP Fallback | ✅ 可用 | 跨平台 Unix Socket JSON-RPC 命令行工具；支持 `adopt` L3 零注入凭据纳管及可选 UDP `19051` (`"ZM19"`) 穿透 |
| 对接 `zmesh-agent` (`zmesh-mod-zmesh-ext`) | 🚧 可选扩展 | `ZMesh-Ext v1` (`OUI 02:5A:4D`) 线缆协议规范与可选模块（详见 [`docs/ZMESH-EXT-V1-SPEC.md`](docs/ZMESH-EXT-V1-SPEC.md)） |

---

## 架构设计

```text
  LuCI 25.12 (luci-app-zmesh)   /   zmesh-ctl CLI   /   未来非 OpenWrt WebUI
                       │ (Unix Domain Socket JSON-RPC 2.0)
                       ▼
  ┌─────────────────────────────────────────────────────────────────────┐
  │ zmeshd (拓扑状态机 / 1905.1 WSC Registrar / 动态 L2 BPF / 凭据保险箱) │
  │   └── hooks.d/roam.d/*  (默认 bridge fdb，支持外部平台无侵入挂载)     │
  └──────────────────────────────┬──────────────────────────────────────┘
                                 │ ABI v1 内部接口 (零厂商硬编码渗透)
  ┌──────────────────────────────▼──────────────────────────────────────┐
  │ zmeshd-ir (协议翻译引擎：Wire / L3 RPC <-> Canonical IR)              │
  │   ├── [L2 原厂模块]   easymesh / tplink_tpds / zte_oem / zml2        │
  │   ├── [零注入模块]    owrt_ubus (QWRT/OpenWrt) / aimesh (QMesh/ASUS) │
  │   ├── [可选代理模块]  zmesh_ext (ZMesh-Ext v1, OUI 02:5A:4D)         │
  │   └── [热加载声明库]  /usr/share/zmesh/profiles/*.json               │
  └─────────────────────────────────────────────────────────────────────┘
```

### 协议模块按需裁剪与全量构建

所有 7 个协议模块均支持 **编译期静态裁剪** 与 **运行时独立 `.so` 子包安装**：

- **全量模式（默认）**：`CONFIG_ZMESH_BUILD_FULL=y` 将全部 7 个协议模块静态编入 `zmeshd`，开箱即用。
- **精细裁剪模式**：关闭 `CONFIG_ZMESH_BUILD_FULL`（若同时关闭 `CONFIG_ZMESH_ENABLE_DLOPEN` 则启用 `-DZMESH_STATIC_ONLY -Wl,--gc-sections`，未选模块的符号及 RSA-2048/AES-256-ECB 密码学原语将被链接器 100% 物理剥离），或按需仅安装 `zmesh-mod-owrt-ubus`、`zmesh-mod-aimesh`、`zmesh-mod-tplink-tpds` 等独立 `.so` 插件包。
- **双零注入共存优先级**：当 QWRT `R26.12.20+` 开启 QMesh (`role='node'`) 广播含 `OUI F8:32:E4` 的 LLDP 帧时，`aimesh` 模块以优先级 `92` 接管，`owrt_ubus` 自动退让（返回 `0`）；对于未含 QMesh 的旧版 QWRT 或原版 OpenWrt/ImmortalWrt，`owrt_ubus` 以优先级 `75` 接管。

---

## 仓库目录结构

```text
.
├── docs/
│   ├── ZMESH-EXT-V1-SPEC.md             # ZMesh-Ext v1 开放扩展协议规范 (OUI 02:5A:4D)
│   └── ZERO-INJECT-PROTOCOLS-DEDUCTION.md # 双零注入组件 64 轮逆向推演与 18 项反证台账
├── zmesh/                               # 核心控制端与翻译器软件包
│   ├── Makefile                         # OpenWrt 25.12 软件包与 7 模块 Kconfig 裁剪定义
│   ├── Makefile.standalone              # 脱离 OpenWrt 的独立 POSIX C11 构建与 4 套 ASAN 测试
│   ├── include/                         # 共享 common / crypto / 1905.1+LLDP / IR / ABI v1 头文件
│   ├── src/
│   │   ├── common/                      # 零依赖基础库、RSA-2048/AES-256/DH-1536 与 1905.1/LLDP 编解码
│   │   ├── translator/                  # zmeshd-ir 翻译器核心与条件编译内置注册表
│   │   ├── modules/                     # 7 个双模协议模块（内置 & 动态 .so 同源编译）
│   │   ├── profiles/                    # 声明式 JSON 机型 Profile
│   │   ├── daemon/                      # zmeshd 守护进程与 Linux AF_PACKET+BPF I/O
│   │   └── cli/                         # zmesh-ctl 跨平台 JSON-RPC CLI
│   ├── files/                           # OpenWrt UCI 配置、procd 服务与通用 roam.d 钩子
│   └── tests/                           # 控制器裁剪/全量测试 + owrt_ubus / aimesh 数字孪生测试套件
└── luci-app-zmesh/                      # OpenWrt 25.12 LuCI 界面软件包
```

---

## 快速开始

### 1. 脱离 OpenWrt 的独立 POSIX 构建与数字孪生验证（Linux / macOS）

```sh
# 全量构建并运行全部 4 套 ASAN+UBSAN 测试（含裁剪动态加载、owrt_ubus 与 aimesh 数字孪生反证）
make -C zmesh -f Makefile.standalone clean all

# 按需裁剪构建（示例：仅编入 EasyMesh + 两个零注入模块，不含 zmesh_ext）
make -C zmesh -f Makefile.standalone \
  ZMESH_BUILTIN_MODS="easymesh owrt_ubus aimesh" \
  ZMESH_DYN_MODS="" bins
```

### 2. 零注入节点纳管与常用运维命令

```sh
# 查看已加载的协议模块（7 模块内置/动态状态）
zmesh-ctl modules

# 零注入纳管原版 QWRT / OpenWrt 路由器（密码仅驻留 zmeshd 内存保险箱，不落盘）
zmesh-ctl adopt 192.168.1.2 --proto owrt_ubus --user root --pass 'YourAdminPassword'

# 零注入触发 QWRT QMesh (role=node) 或华硕 AiMesh 子节点发现与加密配网
zmesh-ctl adopt 192.168.1.3 --proto aimesh

# 查看已纳管节点并下发全网 Wi-Fi 意图同步（owrt_ubus 自动执行 30s 防失联 2PC 确认）
zmesh-ctl nodes
zmesh-ctl sync "MyHomeWiFi"

# 触发跨协议 802.11v 漫游引导（自动路由至 1905 BTM / ubus hostapd / AiMesh RAST）
zmesh-ctl roam AA:BB:CC:11:22:33 68:DB:54:AA:11:25
```

### 3. 固件版型默认值（Full / Lite）与本机 Wi-Fi 接管

- `/etc/uci-defaults/91-zmesh-edition` 按版型写一次默认值，与机型无关：
  - `full`：主路由，Mesh 控制器默认开启（有线回程、关闭频段合一、不级联）。
  - `lite`：零配置子节点，zmeshd 关闭、role=agent，由常驻的 zmesh-agent 自动入网。
  - 版型来源：`zmesh.global.edition`（固件 overlay 可在编号小于 91 的 uci-defaults 里设置），否则取编译选项 `CONFIG_ZMESH_EDITION`；都为空时保持包默认值。
  - 每个版型只执行一次（`edition_applied`），尊重 `user_disabled`，不会改动已入网的子节点。
  - `full` 不会打开用户关掉的 Mesh（升级前 `enabled=0` 原样保留）；只有未入网的 Lite 默认值（`role=agent`、`onboard_state=unconfigured`、无 `fttr_slave`）才改成控制器。
- 控制器接管本机 Wi-Fi 时，用户 AP 上被修改的选项先保存为 `zmesh_orig_<opt>`；关闭 Mesh（或 role=master）时执行 `sync-local-wifi --restore` 原样还原。
- 频段合一（`smart_connect`）关闭时，各频段的 SSID/密码/加密按同一规则取值，控制器本机（`sync-local-wifi`）和下发给子节点的（zmeshd）一致：
  - 2.4G：`ssid`、`passphrase`、`encryption`。
  - 5G（每个 5G 射频）：`ssid_5g`，留空为 `ssid` + `essid_suffix`（超过 32 字节时截短 `ssid`，不切断 UTF-8 字符）；`key_5g`、`encryption_5g` 留空跟随 2.4G。
  - 第三频段：设了 `ssid_5gh` 时用它和 `key_5gh`、`encryption_5gh`（留空跟随 5G）；没设时整体跟随 5G，残留的 `key_5gh`/`encryption_5gh` 不生效。本机的第二个 5G 射频和 6G 射频用这组值；子节点只有 6G 射频用它，1905 区分不出第二个 5G 射频，子节点的 5G 射频一律用 5G 的值。6G 射频的加密在本机固定为 SAE。
  - 一个 M1 同时报 2.4G、5G、6G 且三组值都不同时，一个 1905 帧只放得下两个 WSC TLV，6G 跟 5G 走同一个 TLV，这类子节点的 6G 射频拿到的是 5G 的值。
  - 留空的选项原样写进 zmeshd 的配置 JSON（`*_5g`、`*_5gh`），由 zmeshd 按当前 2.4G 值解析，sync RPC 改了 2.4G 后，跟随它的频段一起变。
- 访客 Wi-Fi 只在本机、且本机做路由时可用，用自己的网络：网桥 `br-zmguest`、接口和 DHCP `zmesh_guest`（空闲的 /24）、防火墙区域 `zmguest`（只能去 WAN，对路由器只开放 DHCP、DNS 和 IPv6 必需的 ICMPv6）。这些段由 `sync-local-wifi` 建立，关闭访客 Wi-Fi 或 Mesh 时全部删除；旧版本接在 LAN 上的访客 AP 在下次同步时移过来。
  - 不做路由的机器（LAN 从 DHCP 取址或设了网关、没有 WAN 区域）不建访客 AP，页面拒绝开启。
- 定时规则（`timer` 段）、访客限时关闭和“全部关灯”由 `/etc/init.d/zmesh-sched` 每分钟执行一次 `/usr/libexec/zmesh/sched`，没有内容可做时不驻留：
  - 只在 NTP 校时之后执行（`/etc/hotplug.d/ntp/50-zmesh-sched`）；当前被定时关闭的内容只写在 `/var/run/zmesh/sched.json`，重启后先全部恢复。
  - 关闭 Wi-Fi 用的是“整网关闭频段”的同一套机制；`backhaul_policy` 为 `auto`/`wireless` 时 5G 保持开启。
  - 定时重启只重启本机，只在开始时间后 5 分钟内、开机满 10 分钟时执行，并先把这一次写入 `/etc/zmesh/sched-reboot`，写不进去就不重启。
- 密码必须是 8..63 个字符或 64 位十六进制，任何一个会用到的频段不满足就不会变成开放网络：
  - LuCI 保存时拒绝（频段合一打开时，存下来的 5G 密码也检查）。
  - 直接改 uci 的情况：Mesh 不启动（RoomPON 需要时 zmeshd 仍以 `--mgmt-only` 运行），reload 时保持当前运行的配置，日志写明是哪个频段（`logread -e zmeshd`）。
  - `sync-local-wifi` 不动这个 AP，sync RPC 返回错误。
  - 访客/IoT 不填密码是有意的开放网络；填了但长度不对时不建这个 AP。
  - 密码留空、加密不是 none 的未配置默认 profile 不在此列，行为不变。
- `role=auto`（LuCI 里的“自动检测”）目前没有任何检测逻辑，不会自己变成控制器或子节点：
  - 本机 Wi-Fi 按控制器处理：接管、关 zmesh-agent。
  - zmeshd 不当注册方：不回 AP-Autoconfig Search 和 WSC M1，不查拓扑，不做 11v 仲裁，不发 Renew，TP-Link TPDS 和 ZTE ACD 应答也关着。
  - 本机射频的 11k/FT 照常维护。
  - 要配置子节点请用 `controller`。
- 由 `91-zmesh-edition`（full）或 `90-zmesh-migrate` 经 uci 开启、仍是默认配置（SSID `ZMesh`、无密码）的控制器带 `import_local_wifi=1`，首次启动会把用户现有 AP 的 SSID/密码导入配置，开启 Mesh 不改 SSID。包默认配置不导入，zmesh-agent 照常自动入网。
- 接管和导入都不降低安全性、不动 Wi-Fi 7 MLO、不动关掉的 Wi-Fi：
  - 只接管开着的射频上开着的用户 LAN AP（单射频）；射频或 AP 关掉的（纯有线使用）原样不动。MLO AP 从不改写。
  - 导入要么全部原样导入，要么不导入：每个要接管的射频的 SSID、加密方式、密码都必须能被 Mesh 配置原样带给子节点（open、`psk2`/`psk2+<cipher>`、`psk-mixed`、`sae`、`sae-mixed`；`sae+ccmp`、`psk3` 这类会被 zmeshd 当成混合模式发给子节点的不算），隐藏设置各频段一致；OWE、企业级（`wpa2`/`wpa3`…）、`sae-ext` 等不能原样携带的，整台不导入，本机 Wi-Fi 不动。某射频只有 MLO AP 时从 MLO AP 导入。
  - Mesh 配置里的加密方式或密码无法原样应用（不支持的模式、密码不是 8..63 字符或 64 位十六进制）时，该 AP 原样保留，不会变成开放网络；6 GHz 上 PSK/混合模式改为 SAE（只升不降）。
  - 有线控制器（`role=master`，管理子节点、不动本机 Wi-Fi）：从 zte-meshd 迁移时保持 `master`，不再改成 `controller` 并导入/接管本机 Wi-Fi；zmesh-agent 对开启的 `master` 一律让出，不会把主路由当成 FTTR 从机纳管。
  - Mesh 的 MAC 过滤关闭时保留用户自己的 `macfilter`/`maclist`（之前被 Mesh 改过的还原为用户原值）。
  - MAC 名单随加密的 WSC M2 下发给同固件的子节点（能力位 `ACL`，旧子节点收不到、也不受影响），写到子节点主 Wi-Fi 的 `macfilter`/`maclist`；子节点上用户自己的名单先存为 `zmesh_acl_*`，关闭名单或解绑后还原。
- 漫游引导：
  - 引导本机的弱信号终端前先用 802.11k 信标测量问它能收到哪些 AP；没有测量值时只发可拒绝的 BTM，不强制断开。
  - 同一终端 60 秒内被引导 3 次后，1200 秒内不再引导。
  - 终端绑定的节点/频段（`config client` 的 `pinned_node`/`pinned_band`）：不在那里就请它过去，在那里就不再引导走；绑定的节点不在线时按普通漫游处理。

### 4. 原厂中兴 FTTR 从光猫（RoomPON，`zte_oem` 模块，默认在 FTTR 主光猫上开启）

原厂从光猫（G1615 系列、G2715V6）上电后通过 RoomPON（TCP `23003`/`23002`）向主光猫登记。`zte_oem` 模块充当主光猫一侧：接受登记，下发 Mesh 开关、WAN 灯、主光猫 OUI/SN 和链路信息，并可查询从光猫的状态、终端、Wi-Fi 和光模块信息。没有单独的守护进程；登记并通过 zmesh 准入的从光猫显示为 zmesh 的节点。

编译选项 `CONFIG_ZMESH_ZTE_ROOMPON`（中兴平台默认编入，其它平台默认不编入，依赖 `json-c` 和 `zlib`）只决定是否编入。开关是 `zmesh.roompon.enabled`，缺省为 1；没有 `zmesh.roompon` 时首次启动由 `92-zmesh-roompon-migrate` 建立。关闭：

```sh
uci set zmesh.roompon.enabled=0
uci commit zmesh
/etc/init.d/zmeshd reload

zmesh-ctl mod-call zte_oem '{"op":"status"}'
zmesh-ctl mod-call zte_oem '{"op":"list"}'
```

Mesh 和 RoomPON 都关着时 LuCI 会停用 `zmeshd` 服务；之后只用 uci 重新打开 RoomPON，要先执行 `/etc/init.d/zmeshd enable` 再 reload（在 LuCI 页面打开则自动处理）。

LuCI 在「网络 → Mesh 组网 → 原厂从光猫」（编入了 RoomPON 并装有 `zte_fttr` 配置时显示）。

- 默认只在 FTTR 主光猫（`zte_fttr.global.enabled=1`）上运行；`require_fttr=0` 取消这个条件。
- Mesh 关闭时 `zmeshd` 以 `--mgmt-only` 运行，只管理从光猫：不收发 1905，不改 Wi-Fi。
- RoomPON 不同步 Wi-Fi 名称和密码，这部分走 EasyMesh。
- 修改从光猫设置的操作默认拒绝，分别由 `allow_mf_set`、`allow_wifi_set`、`allow_reset` 打开，并且要带确认词；重启和升级没有开关，也要带确认词。例外：zmesh 节点操作里的射频设置只看 `allow_mf_set`。
- `perf`（ZSCP 性能数据，事件 44，调试用）默认会直接拒绝并说明原因：能力表里没有 44 时从光猫会丢弃应答。要用时在 `list master_cap` 里写全默认的事件（0-23、30-36、46，每个一项）并加上 44，再让从光猫重新登记（例如重启它）。G1615 只应答字段 6、7、9、18、19、20、23、24、33，其它字段会超时。
- 从光猫接受重启指令后显示为「重启中」（`rebooting`），重新登记或再次发来报文后恢复在线；如果它其实没有重启，最迟约两分钟后主动查询一次，有应答就恢复在线。
- **RoomPON 没有认证，登记时也不核对对方是否在光纤侧**：`br-lan` 上的任何主机都能登记成从光猫（原厂主光猫也不认证）。监听只绑定 `listen_device`（默认 `br-lan`）；登记的 MAC 要通过 zmesh 自己的准入（`wps_gate_1905`）才会成为 Mesh 节点。

---

## 开源协议

本项目基于 [GPL-2.0-only](LICENSE) 许可协议开源。
