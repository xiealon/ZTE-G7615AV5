# SPDX-License-Identifier: GPL-2.0-only
#
# Star-Net Ruijie T60G (ZX279131, 512 MiB DDR3, 256 MiB NAND, 4GE + XG-PON)
# T60G stock U-Boot bootcmd reads kernel0 (NAND 0x200000) containing the
# 480-byte ZTE vendor header + FIT and runs `bootm 0x880001e0`.  kernel0 is
# the active boot slot for sysupgrade; u-boot and all other partitions are
# left untouched.

define Device/ruijie_t60g
  $(Device/zx279131-onu)
  DEVICE_VENDOR := Ruijie
  DEVICE_MODEL := T60G
  DEVICE_DTS := zx279131-ruijie-t60g
  DEVICE_PACKAGES += kmod-zx279131-omci1
  SUPPORTED_DEVICES += ruijie,t60g
  KERNEL := kernel-bin | gzip | fit-64bit gzip $$(KDIR)/image-$$(firstword $$(DEVICE_DTS)).dtb with-initrd
  IMAGES := sysupgrade.bin
  IMAGE/sysupgrade.bin := append-kernel | zte-onu-kernel-slot 0x01c00000 | append-metadata
endef
TARGET_DEVICES += ruijie_t60g
