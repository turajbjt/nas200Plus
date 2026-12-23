# Factory Reference Assets

The two files in this directory were extracted unmodified from the official Linksys GPL source release (`NAS200_V34R62_GPL.tgz` / `nasi200-164.tar.bz2`) so that `make all` can produce a byte-exact, stock-compatible 8 MB `.bin` factory image without requiring users to download the 198 MB legacy archive:

| File | Size | Purpose & Provenance |
| :--- | :--- | :--- |
| `nd51.pid` | 113 bytes | SerComm/Linksys NAS200 hardware Product ID header (`sErCoMm` signature payload) |
| `redboot.bin` | 128 KiB | Stock eCos/RedBoot bootloader (GPL-2.0 with eCos exception, built Jun 22 2007) |

> **Safety Note:** `redboot.bin` is included **only** to populate bytes `0x7e0000..0x800000` when packing a full 8 MB factory `.bin` image. Runtime updates (`nas200-update flash` and `nas200-update usb`) **never** write to `mtd3` (`Redboot`), and our Linux 6.12 kernel mounts `mtd3` read-only (`128k(Redboot)ro`).
