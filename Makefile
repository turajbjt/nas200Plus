VERSION ?= $(shell cat VERSION 2>/dev/null || echo 0.3.0)
IMAGE   := nas200-builder
UID     := $(shell id -u)
GID     := $(shell id -g)
WORKDIR := $(CURDIR)

DOCKER_RUN := docker run --rm \
	-v "$(WORKDIR):/work" \
	-e NAS200_VERSION="$(VERSION)" \
	-w /work \
	$(IMAGE)

OUT_FLASH := out/flash
OUT_USB   := out/usb
REL_DIR   := out/release

.PHONY: all docker flash usb pack-flash pack-usb rebuild-kernel test-unit test-qemu clean help

help:
	@echo "NAS200+ Build Targets:"
	@echo "  make docker          Build pinned Buildroot 2026.02 LTS Docker builder"
	@echo "  make all             Build Flash Rescue (.bin + OTA) and USB A/B OS (.img + OTA)"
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

usb: $(OUT_USB)/.config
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
