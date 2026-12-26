FROM ubuntu:22.04@sha256:74b12b11ffa550fba1929ad4d8d16533c34f6612728469671afba1b03b66881c
ENV DEBIAN_FRONTEND=noninteractive NBT_TOOLCHAIN=/opt/nbt-toolchain-1.6.0 NBT_SDK_DIR=/opt/sdk
COPY apt-packages.txt /tmp/
RUN --mount=type=bind,from=inputs,target=/inputs,ro \
    rm -f /etc/apt/apt.conf.d/docker-clean && \
    cp -a /inputs/apt/lists/. /var/lib/apt/lists/ && \
    cp /inputs/apt/archives/*.deb /var/cache/apt/archives/ && \
    xargs -r apt-get install -y --no-install-recommends --no-download < /tmp/apt-packages.txt && \
    rm -rf /var/lib/apt/lists/* /var/cache/apt/archives/*.deb
RUN --mount=type=bind,from=inputs,target=/inputs,ro set -eu; \
    tar -xJf /inputs/llvm.tar.xz -C /opt; \
    for name in sdk manager EGL-Registry OpenGL-Registry font8x8 libretro-common lvgl mbedtls; do tar -xf "/inputs/$name.tar" -C /opt; done; \
    test -f "$NBT_TOOLCHAIN/armv7a-nbt/qnx/target.mk"; \
    make -C /opt/sdk -j3 libs-host libs-qnx
COPY package.sh verify.py smoke.py /opt/
WORKDIR /app
