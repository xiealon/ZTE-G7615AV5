# CMDC DCMG150 安装与恢复指南

- **适用机型**：CMDC DCMG150（Combo PON + FTTR 下行 + MT7916 Wi-Fi 6 网关）
- **Target Profile**：`cmdc_dcmg150`
- **硬件规格**：`ZX279133`（双核 A53 @ 1 GHz）、512 MiB DDR、256 MiB 并行 Denali NAND（Toshiba `TC58BVG1S3HTA00`，128 KiB 擦除块 / 2 KiB 页 / 64 B OOB，ECC step 512 / 4 bit）、Combo PON（GPON / XG-PON，双 BOSA）+ 1× 2.5G (`Motorcomm YT8821` @ MDIO1 PHY5，挂 `ZX279201A` 伴随桥) + 3× 1G + FTTR 下行 mini-OLT (`UX3326C`) + 独立 GPIO 面板灯（见第九节） + MT7916 Wi-Fi 6
- **引导方式**　原厂 `zxboot-ubi`。`zxboot` 读取 `others+0x400000` 的 `ZXICVID` 选择 FIT 配置。样机的 SOFT VID 为 `0x02080002`，对应 `conf@02080002`。正常从闪存引导无需手改 `bootcmd` 或 `bootargs`。

> [!WARNING]
> **首刷会覆盖原厂两个内核槽和六个数据区，无法靠切换启动槽回退。** 本文适用于原厂布局的 DCMG150 V1。请先读第四节，核对原厂分区、同机备份和独立恢复手段。曾用过第二段起于 `0x04c00000` 的旧布局，或来源不明的设备，请停止安装。

> [!NOTE]
> 一台 V1 样机已通过 LAN3 热重启 TFTP、LuCI 首刷、原厂 `zxboot` 普通重启及断电冷启动。实测使用第三节的免拆机实验入口。推荐的串口入口沿用同类机型的方法，两者进入 RAM 后共用安装步骤。光业务、FTTR 和其他限制见[已知问题](#九已知问题)。

## 一、所需固件文件

从同一构建取得以下两个文件，分别与发布的 SHA-256 校验值核对。若只有内存包，请确认分支和配置，勿搭配旧版或其他机型的升级包。

| 用途 | 文件名 |
| --- | --- |
| TFTP 启动 RAM 系统 | `zwrt-zte-zx279133-cmdc_dcmg150-initramfs.itb` |
| 在 ZWRT 内安装到 NAND | `zwrt-zte-zx279133-cmdc_dcmg150-squashfs-sysupgrade.bin` |

## 二、备份与接线

1. 在原厂系统记录 `cat /proc/mtd`、分区物理起点、NAND 几何、坏块表和启动环境。按原厂物理范围备份本机全部分区，尤其是第四节所列八个覆盖区、引导环境、出厂参数及光口和无线校准数据。备份移到电脑并核对摘要，记录工具的 ECC、OOB 和跳坏块方式。切勿公开原始备份。
2. 确认即使两个内核槽均无法引导，也能独立启动恢复环境或离线恢复 NAND。断开上下行光纤，保持供电稳定。样机的 PON 和自动校准默认启用，FTTR 默认关闭。
3. 电脑直连 LAN3，静态设为 `192.168.1.2/24`，与其他网络隔离。仅把已核验的 `.itb` 复制到 TFTP 根目录并改名为 `dcmg150-initramfs.itb`，仅在该网卡上提供临时 TFTP 服务。
4. 使用串口时先断电，接 3.3 V USB-TTL，交叉连接 TX/RX 并共地，**不接 VCC**。设置 `115200 8N1`，关闭流控。

## 三、安装步骤

### 1. 进入 initramfs

**串口入口（推荐）**　在 U-Boot 倒计时中断启动，先用 `printenv bootcmd bootargs` 确认原厂引导和选槽信息。以下设置仅在当前会话生效，**不要执行 `saveenv`**。

```text
setenv ipaddr 192.168.1.1
setenv serverip 192.168.1.2
tftpboot 0x88000000 dcmg150-initramfs.itb
```

确认传输成功、字节数与本地一致，且机型和配置节点匹配，再单独执行下列命令。传输失败不要继续 `bootm`。

```text
bootm 0x88000000#conf@02080002
```

<details>
<summary>免拆机实验入口（原厂管理员权限，涉及保存引导环境）</summary>

仅在已有合法原厂 root 会话、可靠的环境维护工具和独立救援手段时考虑。样机 U-Boot 为 `133-ZXW.CH.02`，原厂 `bootcmd=zxboot`。仅开启 TFTP 再断电上电不会自动下载镜像。**必须在首刷前解决如何撤销临时设置的问题**，ZWRT 的 `boot` 为只读，普通 LuCI 升级不会清理这些变量。

1. 记录本机每个键的原值及是否存在，保留 `bootargs` 和设备地址 `192.168.1.1`。样机的临时设置为 `serverip=192.168.1.2`、`bootdelay=2`、`autoload=no`、`netretry=no`、`tftptimeout=1000`、`tftptimeoutcountmax=2`，以及下面的 `bootcmd` 值。该值由 U-Boot 解释，不能作为 Linux 命令执行。

   ```text
   mw.l 0x88000000 0; tftpboot 0x88000000 dcmg150-initramfs.itb; bootm 0x88000000#conf@02080002; zxboot
   ```

2. 通过已验证的本机维护途径保存后读回，校验环境 CRC 及变更范围。从原厂系统 `sync` 后普通 `reboot`。样机仅验证了 LAN3 热启动下载。末尾的 `zxboot` 仅在前序命令返回时才有机会执行，无法挽救内核卡死。
3. RAM 启动后立即停服，安装后用预先准备的维护途径恢复这七个键，原来不存在的键要删除。样机恢复为 `bootcmd=zxboot`，保留首启后指向 `kernel1` 的现行 `bootargs`，再次读回核对 CRC 和变更范围。不要覆盖整个旧环境。

样机清理用到绑定本机的临时维护工具。此处只记录实验条件，不提供通用写入工具。无法安全保存和撤销环境时，请使用串口入口。

</details>

### 2. 在 RAM 中核对布局

**关闭电脑 TFTP 服务**，防止重启后再次进入 RAM。访问 `192.168.1.1`，在 ZWRT 终端只读检查。

```sh
cat /tmp/sysinfo/board_name
mount
cat /proc/mtd
for d in /sys/class/mtd/mtd[0-9]*; do
    [ -f "$d/name" ] || continue
    printf '%s  offset=%s  size=%s  flags=%s\n' \
        "$(cat "$d/name")" "$(cat "$d/offset")" "$(cat "$d/size")" "$(cat "$d/flags")"
done
```

- 板名应为 `cmdc,dcmg150`，根文件系统为 `tmpfs`，未使用闪存上的 `/rom`、`/overlay`。原厂首刷时若已发现不明 UBI 卷，先查清来源。
- 按第四节逐项核对偏移和大小（sysfs 通常以十进制字节显示）。仅 `kernel1`、`ubiconcat0`、`ubiconcat1` 和逻辑 `ubi` 的 `flags` 应含 `0x400` 写位，其余七区应只读。信息缺失或不符就停下。这里显示的是**本次内核声明的布局**，不能据此推断此前写入的布局。

### 3. 写入闪存

在 [LuCI 系统升级页](http://192.168.1.1/cgi-bin/luci/admin/system/flash) 登录（默认 `root` 空密码），上传第一节的 `squashfs-sysupgrade.bin`，核对大小和 SHA-256，取消“保留配置”，检查通过后确认。**不要上传 `.itb`，不要在原厂 Web 页面刷入，也不要强制升级。** 若提示不兼容或空间不足，请停止。写入及首启期间保持供电，等待 LAN3 恢复。

也可改用命令行。将升级包传入 `/tmp` 并核对摘要后执行，校验失败时不要继续。

```sh
img=/tmp/zwrt-zte-zx279133-cmdc_dcmg150-squashfs-sysupgrade.bin
sysupgrade -T -n "$img" && sysupgrade -n "$img"
```

### 4. 验收持久化

保持 TFTP 关闭。确认 `/rom` 为 SquashFS、`/overlay` 为 UBIFS、根为 overlay，`ubi` 附加正常。若仍是 `tmpfs` 根，请先排除重复进入 RAM，勿重复刷写。

```sh
cat /etc/os-release
mount
ubinfo -a
dmesg | grep -Ei 'ubi|ecc|jffs2|disabling irq'
immortalwrt-ppu-selftest --all
immortalwrt-ppu-selftest --all --json
```

设置管理密码。确认临时引导项已撤销，先普通重启，系统稳定后执行 `sync`，再断电约 15 秒重新上电。两次都应能直接从闪存启动，复查挂载、管理页、LAN 和无线状态。光纤断开时自检通过不能证明光业务可用。

## 四、185 MiB 分区布局和兼容性

两种布局都使用原厂 `kernel0` 所在的 32 MiB 作为第一段，`kernel1` 仍位于 `0x02200000`。第二段均为 153 MiB，物理范围相差 16 MiB。下表的结束地址不包含在区间中。

| 布局 | 第二段开始 | 第二段结束 | 涉及的原厂数据 |
| --- | --- | --- | --- |
| 旧版 | `0x04c00000` | `0x0e500000` | 包含 usercfg、middleware、wlan，保留 security_plugin |
| 本版 | `0x05c00000` | `0x0f500000` | 包含 phoneapp0/1、osgi0/1、plugin_data、security_plugin，保留 usercfg、middleware、wlan |

**不支持跨布局直接升级。** 两版可能通过相同的板名和镜像检查，升级程序不能据此识别旧布局。若曾按旧布局写入，请先用同机备份按原厂范围恢复受影响的数据（包括 `wlan`），确认原厂能启动并重新核对分区。不要混用两版的内核和 UBI，切换 DTS 无法还原被覆盖的数据。

本版覆盖 `kernel0`、`kernel1`、`phoneapp0`、`phoneapp1`、`osgi0`、`osgi1`、`plugin_data`、`security_plugin`。物理范围共 217 MiB，其中 `kernel1` 存放带原厂头的 FIT。两个 `ubiconcat` 成员按顺序拼接为 185 MiB 的逻辑 `ubi`（`0x0b900000`），实际可用容量还要扣除坏块、预留块及 UBI 开销。`ubi` 不额外占用物理空间。

| 分区名 | 起始偏移 | 大小 | 说明 |
| :--- | :--- | :--- | :--- |
| `boot` | `0x00000000` | `2 MiB` | 原厂 U-Boot（RO） |
| `ubiconcat0` | `0x00200000` | 32 MiB | 第一段，原厂 kernel0（可写） |
| `kernel1` | `0x02200000` | 32 MiB | 内核槽（可写） |
| `others` | `0x04200000` | `6 MiB` | 原样保留，含 `ZXICVID` SOFT VID `0x02080002`（决定 `zxboot` 配置节点）与尾部 `PerformanceTest` profile 字符串（RO） |
| `parameter tags` | `0x04800000` | `4 MiB` | MAC / SN / 出厂参数、原厂 MT7916 EEPROM 备份 `MT7916_EEPROM_bak.bin`（RO） |
| `usercfg` | `0x04c00000` | 8 MiB | 原厂配置（RO） |
| `middleware` | `0x05400000` | 4 MiB | 原厂中间件（RO） |
| `wlan` | `0x05800000` | 4 MiB | 原厂无线校准（RO） |
| `ubiconcat1` | `0x05c00000` | 153 MiB | 第二段，包含原厂安全插件（可写） |
| `GN25L95_datas` | `0x0f500000` | 1 MiB | 光模块校准数据（RO） |
| 未映射 | `0x0f600000` | 10 MiB | 保持原样，不创建可写 caldata |

原厂 `whole` 是全片别名。分区编号在原厂与 ZWRT 之间可能不同，切勿按固定编号或通过 `whole` 写入。

### 回退原厂

若只临时启动了 RAM 且未安装到闪存，关闭 TFTP，撤销任何已保存的临时引导项，再重启即可。已写入后没有原厂备用槽。请在独立恢复环境中确认目标卷均未挂载、对应 UBI 已分离，再按原厂物理边界和原备份的坏块处理方式恢复上述八区，逐区读回校验。核对本机原厂引导环境与选槽信息，关闭 TFTP 后验证原厂冷启动。不要在运行中的闪存根文件系统上回写，也不要整片覆盖引导器和校准区。

---

## 五、GPON 序列号与光模块校准数据

样机的工厂 tag 512 为条码，tag 2176 为四字符厂商标识。DTS 通过 `/soc/bdinfo@0/zte,vssn-pad-trailing-zero` 声明短 VSSN 格式。只有 tag 2177 恰好是七个十六进制字符时，工具才在右侧补一个 0。例如合成值 `aB12ef3` 补为 `aB12ef30`。合法的十二字符 tag 512 仍优先。已有工厂缓存不会自动改写，验证时请区分首次解析和缓存命中。不要公开实际 SN 或原始工厂参数。

> [!NOTE]
> 一台 V1 样机上，GPIO0.7/0.8 接 GPON ZX279511，GPIO0.9/0.10 接 XG-PON UX3361 及下行 UX3326。两条总线上均有地址 `0x51`。请按引脚及芯片特征核对目标，不能只看总线序号或地址。本次未更改 PON 路由或校准写入流程。下文中的注册状态和校准回显来自既有记录，不能证明新批次的光路已通过验收。

DCMG150 是双 BOSA Combo PON：GPON 上行 BOSA 只有 `ZX279511`（GN25L95 类，1310 nm TX / 1490 nm RX），位于主 `i2c-pon` 总线 `0x51`；`UX3326C` 只负责 FTTR 下行，由 `zte-fttrd` 用 `bob_ux3326.bin` 校准，与 GPON 上行无关。原厂 GPON 注册成功路径（`UpModeInfo=0x10008`、`up_mode=0x8`）在 U-Boot 阶段就把 `ZX279511` 判为 MCU 模式、写整表校准。

`zte-pon-calibrate` 在 GPON 模式下读取 `GN25L95_datas/ZX279511.ini`，写入 `ZX279511` 的**原生寄存器页**：

| 段 | 页 | 寄存器范围 |
| :--- | :--- | :--- |
| `[A2]` | `0x80` | `0x00..0x7a` + `0x80..0xff`（含实时 DDM `0x60..0x69`） |
| `[BiasLUT]` | `0x04` | `0x80..0xe8` |
| `[MODLUT]` | `0x05` | `0x80..0xe8` |
| `[APDLUT]` | `0x06` | `0x80..0xe8` |
| `[A2_LUT3]` | `0x02` | `0x80..0xdc` |

`0x7b..0x7f` 是密码/页选寄存器，不作为数据写。不要把 `UX3361.ini` 当作 GPON 侧校准源——`UX3361` 只用于 XG-PON 路径。

> [!IMPORTANT]
> 早期版本把 LUT 写进 UX 风格的 `0x81..0x84` 页，但这颗 GN25L95 类 ZX279511 的这些页只读、写入静默丢失（`apd_lut_head` 恒为 `ff ff ff ff`），导致始终无收光。正确写法是原生页 `0x02/0x04/0x05/0x06`（即上表），此为实机验证的修复。

校准回显 `/var/run/zte-pon-calib.state` 关键字段：`calib_bus=0`、`calib_chip=ZX279511`、`calib_status=applied`、`calib_bytes≈699`，且 `apd_lut_head` 不再是 `ff ff ff ff`（应为 ini 里的 `65 99 66 xx`）。若仍显示 `calib_chip=UX3361`、`calib_bytes=870`，说明校准写到了主 XG-PON BOSA，光路未切到 GPON 侧。

刷机后验证：设 `uci set pon.main.mode=gpon && uci commit pon && reboot`，确认 DDM 出现收光功率、`gpon_rx_st` BIT(4)=0（PSync 锁定）、PLOAM/OMCI 计数增长、ONU 进入 O5。DTS 中 `zte,gpon-ben-polarity-high` 对应原厂 `set gpon polar ben 1`（PON ASIC `0x980ec` BIT(0)=1），`zte,gpon-serdes-a0 = <0x55555555>` 触发 `dt-gpon-a0` 长等待序列，两者均为纯 GPON OLT 注册所需。

---

## 六、2.5G 口排障要点

LAN1 的 YT8821 位于 MDIO1 PHY5（Clause 45，PHY ID `0x4f51ea19`），通过 XMAC3 的 2500BASE-X 接入 ZX279201A。伴随桥由 SSP0 管理，XMAC0 通过 10GBASE-R 与主 SoC 互连。

本版用主 SoC GPIO1.6 复位 ZX279201 伴随芯片，低有效，保持一秒，释放后再等一秒。该时序在样机实验版中可用，尚未测得最短等待时间。请分别检查 SPI 读通路、伴随芯片内部链路和外部网线协商。内部 2500BASE-X 锁定不能证明铜口已经协商到 2.5 Gbit/s。

若刷机后 2.5G 口不亮 / 无链路，按以下顺序核对：

1. 确认加载的是本 profile 的 DTS：`cat /proc/device-tree/model` 应为 `CMDC DCMG150`。
2. 确认伴随桥与 PHY：`dmesg | grep zx279201` 应有 `ethernet-switch@0` probe 日志；`ls /sys/bus/mdio_bus/devices/` 应出现 `14f02000:05`（YT8821 @ MDIO1 PHY5）。
3. 确认 2.5G 网口由伴随桥注册：`ip -s link show lan1` 应存在且 RX/TX 计数增长，`/sys/class/net/lan1/phydev/driver/name` 为 YT8821；SoC 侧 `eth0` 为到伴随桥的 10GBASE-R 通道（`phy-mode=10gbase-r` + fixed-link 10000M）。
4. 若 `lan1` link up 但 DHCP 无租约，检查伴随桥 companion-lan 绑定（`zte,companion-lan=<&zx201_lan>`）与 `kmod-zte-zx279201` 是否装入；sysfs `ethernet_links` 可看伴随桥内部 link。
5. 若以上都对但链路仍不上，检查 U-Boot 是否报告 `outerphy_mode:[5]`；若报告其他值，说明这批硬件用了不同 PHY 地址，请反馈日志以便调整。

---

## 七、Wi-Fi 6（mt76）校准数据说明

本 profile 使用开源 `mt76`。原厂 `wlan` 位于 `0x05800000`，大小 4 MiB。本版为该范围单独保留只读分区。请在改动分区前保存原厂无线校准及 `parameter tags` 中的本机备份。

启动时，`86_zte_wlan_caldata` 检测到 MT7916 后，尝试将 4 KiB EEPROM 准备到 `/tmp/zte-wlan/mt7916_eeprom.bin`，并通过 `/lib/firmware/mediatek/mt7916_eeprom.bin` 提供给驱动。未指定输入文件时，`zte-wlan-caldata` 按以下 MTD 名称顺序查找可用数据。

1. `wlan`
2. `wlan_ext`
3. `usercfg`
4. `caldata`
5. `parameter tags`

提取器支持 JFFS2 中的 `MT7916_EEPROM_bak.bin`。分区存在不代表其中有有效 EEPROM。当前 `platform.sh` 没有在升级前将 EEPROM 自动保存到 `caldata` 的步骤，`sysupgrade -n` 也不提供此保证。

可用 `dmesg | grep zte-wlan-caldata` 核对实际来源，用 `wc -c /tmp/zte-wlan/mt7916_eeprom.bin` 检查长度。若 debugfs 可用，再逐个比较两个 PHY 的 `mt76/eeprom` 与上述文件。不要仅凭一条 `eeprom load fail` 日志判定最终使用了哪份校准。反馈时请脱敏 MAC，不要附上原始 EEPROM。

---

## 八、FTTR 下行（mini-OLT）说明

本版 DTS 将 UX3326C 下行光模块接到 GPIO0.9/0.10 总线，指定 ZX279201 GPIO6 复位，`port@2` 默认禁用。软件包包含 `zte-fttrd` 和 `luci-app-zte-fttr`。一台 V1 样机的原厂资料另指向主 SoC GPIO1.10，复位接线仍需确认。两者都不同于复位 ZX279201 本身的主 SoC GPIO1.6。

该样机的原厂 `GN28L95_datas/UX3326.ini` 与 `parameter tags` 内的备份一致。实验版关闭 FTTR 时，热启动读回的 40 项均与原厂表相同，断电重启后只有 14 项相同。这里只比较静态值，无法据此判断复位是否正确或校准是否完成。本次未更换运行时校准源，也未验证下行终端转发。

---

## 九、已知问题

1. **持久化与回退范围**。V1 样机从原厂经 RAM 首刷后，普通重启、断电冷启均能从 `kernel1` 和 UBI 启动。尚未验证同布局二次升级、其他批次以及冷启动 TFTP 救援。曾在相同布局的较早实验版上恢复原厂并冷启成功，依赖可用的管理入口和同机备份。详见第四节。

2. **热重启时的 IRQ 33**。样机首刷重启和随后普通重启均出现 `Disabling IRQ #33`，断电冷启未复现。该中断关联 PCIe PME、AER 和带宽控制。三次启动均可见无线 PHY，尚未确定告警原因或对无线业务的影响。反馈时请区分冷热启动，附脱敏的 `dmesg` 和 `/proc/interrupts`。

3. **历史 JFFS2 告警**。样机 `parameter tags` 在持久化前已有两处 CRC 告警，普通重启和冷启动后仍可见。冷启时 UBI 报告 2 个坏块、0 个损坏块。两类日志应分开检查，勿因告警擦除出厂参数区。坏块位置和数量因机而异。

4. **光口与网口**。本次安装全程断纤，PPU 自检时 GPON 为 O1，未验证 O5 注册或业务转发。FTTR 默认关闭，UX3326C 复位脚和下行终端转发待确认。LAN3 已以千兆全双工恢复管理。早期 RAM 测试中 LAN1 千兆收发通过，外接 2.5G 对端的协商待测。USB 子项在本次自检中跳过。

5. **CPU 调压**。原厂 `vcc0v8_a53` 已禁用，样机 CPU 固定在 1 GHz。本版禁用 PWM，避免与 GPIO0.14 的 GPON 光路选择及 GPIO0.9/0.10 的辅助 I²C 总线发生引脚冲突。样机的 GPON ZX279511 位于 GPIO0.7/0.8，详见第五节。此配置不提供 PWM 动态调压。

6. **面板灯与按键**。DCMG150 V1 样机逐灯测试确认电源、注册、上网、电话、无线、USB、LAN2 至 LAN4 和下行共十盏灯可由独立 GPIO 控制。GPIO1.7 仍用于 GPON 发射使能。灯位验证只确认控制关系，实际业务状态请另查接口或光口统计。

   红色光信号灯对应的 GPIO2.2 在当前 DTS 中用于上行发射控制，暂不分配给 LED。LAN1 插线后会亮，但未观察到它跟随 GPIO4.2 的亮度写入变化，控制方式待确认。

   WLAN 键使用 GPIO2.3 和 KEY_WLAN。短按 WLAN、RESET 均已在隔离默认动作的内存版中观察到按下和释放事件。默认动作及长按行为尚未验证。
