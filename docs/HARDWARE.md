# Linksys NAS200 Hardware & Firmware Specification

All facts below were verified directly against the official `NAS200_V34R62_GPL` / `nasi200-164.tar.bz2` source tree, RedBoot binary, `images/bind`, `drivers/net/r6040.c`, `drivers/mtd/maps/physmap.c`, `kernel/sys.c`, `pbuttons.ko`, and `Set_Led`.

## 1. Core Hardware

| Component | Specification | Linux 6.12 LTS Driver / Config |
| :--- | :--- | :--- |
| **SoC / CPU** | RDC R3210 (~133–150 MHz, i486SX-class, **no FPU**, no TSC/CX8) | `CONFIG_M486SX=y`, `CONFIG_MATH_EMULATION=y`, `CONFIG_X86_RDC321X=y` |
| **RAM** | 32 MB SDRAM | ~24–28 MB usable; Tier 3 adds USB swap for `fsck`/`mdadm` |
| **NOR Flash** | 8 MB 16-bit CFI NOR at `0xff800000` (128 KB erase blocks) | `CONFIG_MTD_PHYSMAP=y`, `CONFIG_MTD_CFI_INTELEXT=y` |
| **Ethernet** | RDC R6040 10/100 MAC + Realtek RTL8201CP PHY | `CONFIG_R6040=y` (or module) |
| **SATA** | Silicon Image SiL3512 (2x SATA-150, supports 48-bit LBA >2 TB) | `CONFIG_SATA_SIL=y`, `CONFIG_EFI_PARTITION=y` (GPT) |
| **USB** | 2x USB 2.0 (EHCI + OHCI) | `CONFIG_USB_EHCI_PCI`, `CONFIG_USB_OHCI_PCI`, `CONFIG_USB_STORAGE` |
| **GPIO / WDT** | RDC R321x Southbridge PCI `00:07.0` | `CONFIG_MFD_RDC321X`, `CONFIG_GPIO_RDC321X`, `CONFIG_RDC321X_WDT` |
| **Serial UART** | 16550-compatible `ttyS0` at **38400 8N1** (3.3V TTL) | `CONFIG_SERIAL_8250=y`, `CONFIG_SERIAL_8250_CONSOLE=y` |

## 2. NOR Flash Layout (8 MB = `0x800000`)

| Partition | Flash Offset | Physical Addr | Size | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| `mtd0` (`Kernel`) | `0x000000` | `0xff800000` | `0x1c0000` (**1,792 KB**) | x86 `bzImage` |
| `mtd1` (`Initrd`) | `0x1c0000` | `0xff9c0000` | `0x600000` (**6,144 KB**) | SquashFS rootfs (last 70 bytes at `0x7bffba` reserved for SerComm PID) |
| `mtd2` (`Config`) | `0x7c0000` | `0xfffc0000` | `0x020000` (**128 KB**) | Persistent flash config (last 32 bytes at `0x7dffe0` hold image ASCII MD5) |
| `mtd3` (`Redboot`) | `0x7e0000` | `0xfffe0000` | `0x020000` (**128 KB**) | eCos/RedBoot bootloader (**mounted read-only in our kernel!**) |

Kernel command line passed by stock RedBoot (`images/redboot.bin`):
```text
linux -b 0x400000 -l 0x200000 -s 0x600000 -c "console=ttyS0,38400 root=/dev/mtdblock1"
```

Because RedBoot does not pass `mtdparts=`, our kernel sets `CONFIG_CMDLINE_BOOL=y` (appended or built-in) with:
```text
mtdparts=physmap-flash.0:1792k(Kernel),6144k(Initrd),128k(Config),128k(Redboot)ro
```

## 3. Factory Ethernet MAC Address

Verified in stock `drivers/net/r6040.c`:
* The 6-byte factory MAC address lives inside `mtd3` (`Redboot`) at offset **`0x1f9f0`** (flash offset `0x7ff9f0`, physical address `0xfffff9f0`).
* Our boot script reads those 6 bytes from `/dev/mtd3` (if valid and non-zero/non-`ff:ff:ff:ff:ff:ff`) and applies it to `eth0` via `ip link set dev eth0 address ...`, guaranteeing every unit in a multi-NAS fleet keeps its unique factory MAC.

## 4. Stock `.bin` Firmware Image Format (`images/bind`)

Reverse-engineered byte-for-byte from `images/bind`:
1. Exact total file size: `0x800000` (8,388,608 bytes), zero-padded.
2. `0x000000` (`<= 0x1c0000`): `bzImage`
3. `0x1c0000` (`<= 0x5fffba`): SquashFS rootfs (`romdisk`)
4. `0x7bffba` (70 bytes): SerComm PID block = `b"sErCoMm"` + 56 bytes hex-decoded from `nd51.pid` + `b"sErCoMm"`
5. `0x7dffe0` (32 bytes): lowercase ASCII hex MD5 of the entire 8 MB file (computed with `0x7dffe0..0x7e0000` zeroed)
6. `0x7e0000` (`<= 0x020000`): `redboot.bin` (with the same 70-byte PID written at `0x7ff9a0`)

> **Important:** Runtime updates via our firmware **only** touch USB A/B slots (Tier 3) or `mtd0`+`mtd1` (Flash Rescue update) and **never** write to `mtd3` (`Redboot`).

## 5. RDC R321x GPIO Map

Southbridge PCI config registers (`00:07.0`, handled natively by `gpio-rdc321x`):
* Bank 1 (GPIO 0–31): Control `0x80003848`, Data `0x8000384c`
* Bank 2 (GPIO 32–58): Control `0x80003884`, Data `0x80003888`

| GPIO | Direction | Active | Function (Verified from `Set_Led`, `kernel/sys.c`, `pbuttons.ko`) |
| :--- | :--- | :--- | :--- |
| **0** | Output | LOW | Status/Power **Red** LED (`s_error`) |
| **1** | Output | LOW | Status/Power **Blue/Green** LED (`ready`) |
| **2** | Output | LOW | **Disk Full** LED |
| **3** | Input | LOW | Front/rear button input |
| **5** | Input | LOW | Power / Reset button input |
| **6** | Output | LOW | **Disk 1** status LED |
| **9** | Output | LOW | **Disk 2** status LED |
| **11** | Output | LOW | **USB 1** LED |
| **12** | Output | LOW | **USB 2** LED |
| **13** | Output | LOW | Backup / Status LED |
| **14** | Input | LOW | Button input |
| **17** | Output | Rising edge | Board **Power-Off** trigger (paired with GPIO 55 high) |
| **53** | Output | HIGH | **Buzzer** (~150 ms pulse) |
| **54** | Input | LOW | Button input |
| **55** | Output | HIGH | Power-off latch enable |
| **56** | Input | LOW | Button input |
| **57** | Output | HIGH | **Cooling Fan** (`1` = on, `0` = off) |
