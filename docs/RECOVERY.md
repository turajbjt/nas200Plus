# NAS200 Serial Console & RedBoot Recovery Guide

Before flashing a custom kernel onto a physical NAS200 for the first time, attach a **3.3V USB-to-TTL serial adapter** to one bench unit so you can watch early kernel boot output and recover instantly via RedBoot TFTP if needed.

## 1. Buying a Serial Adapter

Get any standard **3.3V logic** USB-to-TTL adapter (FTDI FT232RL, CP2102, or CH340G set strictly to **3.3V** — **never 5V**). You do **not** connect the VCC pin from the USB adapter; connect only **GND, TX, and RX**.

## 2. Serial Connection Settings

Verified directly from stock `images/redboot.bin`:
* **Baud rate:** `38400` *(not 115200!)*
* **Format:** `8N1` (8 data bits, no parity, 1 stop bit)
* **Flow control:** None (hardware & software off)

```bash
picocom -b 38400 --flow n /dev/ttyUSB0
# or:
screen /dev/ttyUSB0 38400
```

> Locate the 4-pin unpopulated UART header (`JP1` / `J1`) on the NAS200 mainboard. Verify `GND` (continuity to metal shielding) and `3.3V` (multimeter, do not connect) first; the remaining two pins are `TX` and `RX` (cross-connect adapter `RX -> board TX`, adapter `TX -> board RX`).

## 3. Entering RedBoot & TFTP Recovery

1. Configure your workstation Ethernet port with a static IP on the same subnet as RedBoot (check RedBoot's boot banner for its default IP, typically `192.168.1.x`, and serve `out/nas200-flash.bin` or individual `bzImage`/`romdisk` files via `dnsmasq` / `tftpd-hpa`).
2. Power on the NAS200 and press **`Ctrl+C`** immediately when you see:
   ```text
   About to boot linux kernel at ... - abort with ^C within ... seconds
   RedBoot>
   ```
3. You can test a new kernel **directly in RAM without even flashing** first:
   ```text
   RedBoot> load -r -b 0x400000 -h <TFTP_SERVER_IP> bzImage
   RedBoot> linux -b 0x400000 -l 0x1c0000 -c "console=ttyS0,38400 root=/dev/mtdblock1"
   ```
   *(RAM-booting `bzImage` lets you verify our Linux 6.12 kernel boots cleanly on real RDC R3210 silicon with **zero flash writes**!)*
4. To restore or flash `Kernel` (`mtd0`) and `Initrd` (`mtd1`) permanently without touching `Redboot` (`mtd3`):
   * First check RedBoot's existing flash map with `fis list` and `help` before writing.
   * Never erase or write `0xfffe0000..0xffffffff` (`Redboot`).

## 4. Tier 3 USB Recovery (No Serial Needed Once Flashed)

Once the Tier 3 Flash Rescue image is running in internal flash:
* **Bad USB OS update:** Automatic A/B boot-counter + hardware watchdog rolls back to the previous working USB slot on next boot.
* **Dead or removed USB stick:** The NAS200 boots cleanly into the immutable Flash Rescue OS with SSH + minimal recovery Web UI so you can format/re-image a replacement USB stick over the network.
