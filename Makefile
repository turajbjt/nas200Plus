VERSION ?= $(shell cat VERSION 2>/dev/null || echo 0.4.0)
IMAGE   := nas200-builder
UID     := $(shell id -u)
GID     := $(shell id -g)
WORKDIR := $(CURDIR)

# Optional compile-time USB OS packages (all runtime opt-in; set MINIMAL=1 or individual WITH_*=0 to omit from image)
MINIMAL         ?= 0
ifeq ($(MINIMAL),1)
WITH_DOWNLOADS  ?= 0
WITH_MINIDLNA   ?= 0
WITH_LCDPROC    ?= 0
WITH_NFSD       ?= 0
WITH_MONITORING ?= 0
else
WITH_DOWNLOADS  ?= 1
WITH_MINIDLNA   ?= 1
WITH_LCDPROC    ?= 1
WITH_NFSD       ?= 1
WITH_MONITORING ?= 1
endif

DOCKER_RUN := docker run --rm \
	-v "$(WORKDIR):/work" \
	-e NAS200_VERSION="$(VERSION)" \
	-w /work \
	$(IMAGE)

OUT_FLASH := out/flash
OUT_USB   := out/usb
REL_DIR   := out/release

.PHONY: all docker flash usb pack-flash pack-usb release-bundle bump release rebuild-kernel test-unit test-qemu clean help

help:
	@echo "NAS200+ Build Targets:"
	@echo "  make docker          Build pinned Buildroot 2026.02 LTS Docker builder"
	@echo "  make all             Build Flash Rescue (.bin + OTA) and USB A/B OS (.img + OTA)"
	@echo "  make release-bundle  Compress USB image (.img.xz) and generate SHA256SUMS.txt"
	@echo "  make bump            Auto-increment VERSION (patch) and update README.md & CHANGELOG.md"
	@echo "  make release         Auto-bump version/docs, run unit tests, build all images, bundle & QEMU E2E"
	@echo "  make usb MINIMAL=1   Build minimal USB OS (omits MiniDLNA, LCDproc, curl, NFSv3, htop/iperf3)"
	@echo "  make usb WITH_MINIDLNA=0 WITH_LCDPROC=0  Customize compiled-in optional packages"
	@echo "  make flash           Build Linux 6.12 LTS kernel + Flash Rescue images"
	@echo "  make usb             Build Tier 3 USB Production OS disk image + A/B OTA bundle"
	@echo "  make rebuild-kernel  Force clean Linux kernel rebuild after editing linux.config"
	@echo "  make test-unit       Run unit tests for tools/mkfw.py and tools/mkusb.py"
	@echo "  make test-qemu       Run 5-stage QEMU i486/32MB end-to-end verification suite"
	@echo "  make clean           Remove all build outputs (preserves dl/ and .ccache/)"

all: flash usb
	@echo "=== Build complete (v$(VERSION)) ==="
	@ls -lh $(REL_DIR)

docker:
	docker build --build-arg UID=$(UID) --build-arg GID=$(GID) -t $(IMAGE) -f docker/Dockerfile docker

$(OUT_FLASH)/.config: buildroot/configs/nas200_flash_defconfig buildroot/board/nas200/linux.config buildroot/board/nas200/busybox.config
	mkdir -p $(OUT_FLASH) dl .ccache
	$(DOCKER_RUN) make -C /opt/buildroot \
		O=/work/$(OUT_FLASH) \
		BR2_EXTERNAL=/work/buildroot \
		nas200_flash_defconfig

flash: $(OUT_FLASH)/.config
	rm -rf $(OUT_FLASH)/build/nas200-tools-*
	$(DOCKER_RUN) make -C /opt/buildroot \
		O=/work/$(OUT_FLASH) \
		BR2_EXTERNAL=/work/buildroot
	$(MAKE) pack-flash

pack-flash:
	mkdir -p $(REL_DIR)
	python3 tools/mkfw.py pack \
		--kernel $(OUT_FLASH)/images/bzImage \
		--rootfs $(OUT_FLASH)/images/rootfs.squashfs \
		--redboot assets/redboot.bin \
		--pid assets/nd51.pid \
		--output $(REL_DIR)/nas200-factory-v$(VERSION).bin
	python3 tools/mkfw.py verify $(REL_DIR)/nas200-factory-v$(VERSION).bin --pid assets/nd51.pid
	python3 tools/mkfw.py pack-ota \
		--kernel $(OUT_FLASH)/images/bzImage \
		--rootfs $(OUT_FLASH)/images/rootfs.squashfs \
		--version $(VERSION) \
		--output $(REL_DIR)/nas200-flash-ota-v$(VERSION).tar.gz

$(OUT_USB)/.config: buildroot/configs/nas200_usb_defconfig buildroot/board/nas200/linux.config buildroot/board/nas200/busybox.config
	mkdir -p $(OUT_USB) dl .ccache
	$(DOCKER_RUN) make -C /opt/buildroot \
		O=/work/$(OUT_USB) \
		BR2_EXTERNAL=/work/buildroot \
		nas200_usb_defconfig
	@if [ "$(WITH_DOWNLOADS)" = "0" ] || [ "$(WITH_MINIDLNA)" = "0" ] || [ "$(WITH_LCDPROC)" = "0" ] || [ "$(WITH_NFSD)" = "0" ] || [ "$(WITH_MONITORING)" = "0" ]; then \
		$(DOCKER_RUN) sh -eu -c ' \
			CFG="/work/$(OUT_USB)/.config"; \
			U="/opt/buildroot/utils/config --file $$CFG"; \
			if [ "$(WITH_DOWNLOADS)" = "0" ]; then $$U --disable BR2_PACKAGE_LIBCURL --disable BR2_PACKAGE_LIBCURL_CURL --disable BR2_PACKAGE_MBEDTLS --disable BR2_PACKAGE_CA_CERTIFICATES; fi; \
			if [ "$(WITH_MINIDLNA)" = "0" ]; then $$U --disable BR2_PACKAGE_MINIDLNA --disable BR2_PACKAGE_FFMPEG --disable BR2_PACKAGE_SQLITE --disable BR2_PACKAGE_FLAC --disable BR2_PACKAGE_LIBVORBIS --disable BR2_PACKAGE_LIBOGG --disable BR2_PACKAGE_LIBID3TAG --disable BR2_PACKAGE_LIBEXIF --disable BR2_PACKAGE_JPEG; fi; \
			if [ "$(WITH_LCDPROC)" = "0" ]; then $$U --disable BR2_PACKAGE_LCDPROC --disable BR2_PACKAGE_FREETYPE; fi; \
			if [ "$(WITH_NFSD)" = "0" ]; then $$U --disable BR2_PACKAGE_NFS_UTILS --disable BR2_PACKAGE_RPCBIND; fi; \
			if [ "$(WITH_MONITORING)" = "0" ]; then $$U --disable BR2_PACKAGE_HTOP --disable BR2_PACKAGE_IFTOP --disable BR2_PACKAGE_NCDU --disable BR2_PACKAGE_IPERF3; fi; \
			make -C /opt/buildroot O=/work/$(OUT_USB) BR2_EXTERNAL=/work/buildroot olddefconfig; \
		'; \
	fi

usb: $(OUT_USB)/.config
	rm -rf $(OUT_USB)/build/nas200-tools-*
	$(DOCKER_RUN) make -C /opt/buildroot \
		O=/work/$(OUT_USB) \
		BR2_EXTERNAL=/work/buildroot
	$(MAKE) pack-usb

pack-usb:
	mkdir -p $(REL_DIR)
	python3 tools/mkusb.py disk \
		--rootfs $(OUT_USB)/images/rootfs.squashfs \
		--version $(VERSION) \
		--output $(REL_DIR)/nas200-usb-disk-v$(VERSION).img
	python3 tools/mkusb.py ota \
		--rootfs $(OUT_USB)/images/rootfs.squashfs \
		--version $(VERSION) \
		--output $(REL_DIR)/nas200-usb-ota-v$(VERSION).tar.gz

release-bundle:
	@for f in \
		$(REL_DIR)/nas200-factory-v$(VERSION).bin \
		$(REL_DIR)/nas200-flash-ota-v$(VERSION).tar.gz \
		$(REL_DIR)/nas200-usb-disk-v$(VERSION).img \
		$(REL_DIR)/nas200-usb-ota-v$(VERSION).tar.gz; do \
		[ -r "$$f" ] || { echo "Missing $$f (run 'make all' first)" >&2; exit 1; }; \
	done
	xz -T0 -6 -kf $(REL_DIR)/nas200-usb-disk-v$(VERSION).img
	cd $(REL_DIR) && sha256sum \
		nas200-factory-v$(VERSION).bin \
		nas200-flash-ota-v$(VERSION).tar.gz \
		nas200-usb-disk-v$(VERSION).img.xz \
		nas200-usb-ota-v$(VERSION).tar.gz > SHA256SUMS.txt
	@ls -lh $(REL_DIR)/nas200-factory-v$(VERSION).bin \
		$(REL_DIR)/nas200-flash-ota-v$(VERSION).tar.gz \
		$(REL_DIR)/nas200-usb-disk-v$(VERSION).img.xz \
		$(REL_DIR)/nas200-usb-ota-v$(VERSION).tar.gz \
		$(REL_DIR)/SHA256SUMS.txt

bump:
	python3 tools/bump_release.py

release:
	@NEW_VER="$$(python3 tools/bump_release.py)"; \
	echo "=== Building & verifying NAS200+ release v$$NEW_VER ==="; \
	$(MAKE) test-unit && \
	$(MAKE) all VERSION="$$NEW_VER" && \
	$(MAKE) release-bundle VERSION="$$NEW_VER" && \
	(cd $(REL_DIR) && sha256sum -c SHA256SUMS.txt) && \
	$(MAKE) test-qemu VERSION="$$NEW_VER"

rebuild-kernel:
	rm -rf $(OUT_FLASH)/build/linux-[0-9]* $(OUT_USB)/build/linux-[0-9]*
	$(MAKE) all

test-unit:
	python3 -m unittest -v tools/test_mkfw.py

test-qemu:
	@if command -v qemu-system-i386 >/dev/null 2>&1; then \
		bash tools/qemu_test.sh "$(VERSION)"; \
	else \
		$(DOCKER_RUN) bash tools/qemu_test.sh "$(VERSION)"; \
	fi

clean:
	rm -rf out/
