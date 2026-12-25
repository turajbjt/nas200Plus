FROM debian:bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive \
    BUILDROOT_VERSION=2026.02.3 \
    BUILDROOT_SHA256=5a59e7501b0b4ec52c41f4bfa79412320e0b37eae5f719605a258e8d0c6fc7fb

RUN apt-get update && apt-get install -y --no-install-recommends \
    bash \
    bc \
    binutils \
    bison \
    build-essential \
    bzip2 \
    ca-certificates \
    cmake \
    cpio \
    curl \
    dosfstools \
    e2fsprogs \
    fdisk \
    file \
    flex \
    g++ \
    gawk \
    gdisk \
    git \
    gzip \
    libelf-dev \
    libncurses-dev \
    libssl-dev \
    make \
    openssh-client \
    patch \
    perl \
    python3 \
    qemu-system-x86 \
    rsync \
    sed \
    squashfs-tools \
    tar \
    unzip \
    wget \
    xz-utils \
    && rm -rf /var/lib/apt/lists/*

# Download, verify SHA-256, and unpack pinned Buildroot LTS inside the image
WORKDIR /opt
RUN curl -fsSL "https://buildroot.org/downloads/buildroot-${BUILDROOT_VERSION}.tar.xz" -o buildroot.tar.xz \
    && echo "${BUILDROOT_SHA256}  buildroot.tar.xz" | sha256sum -c - \
    && tar -xf buildroot.tar.xz \
    && mv "buildroot-${BUILDROOT_VERSION}" /opt/buildroot \
    && rm -f buildroot.tar.xz

# Non-root build user (Buildroot refuses/warns building as root)
ARG UID=1000
ARG GID=1000
RUN groupadd -g ${GID} builder || true \
    && useradd -m -u ${UID} -g ${GID} -s /bin/bash builder || true \
    && chown -R ${UID}:${GID} /opt/buildroot

USER ${UID}:${GID}
WORKDIR /work
ENV BR2_DL_DIR=/work/dl \
    PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
