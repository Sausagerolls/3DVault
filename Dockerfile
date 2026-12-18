# Build args used in FROM lines must be declared before the first stage.
ARG WITH_SLICER=true
ARG ORCA_VERSION=2.4.2

# ---- web build. The bundle is the same on every platform, so it is built on the build
# machine's own platform: npm under ARM emulation is very slow and can hang.
FROM --platform=$BUILDPLATFORM node:22-alpine AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npx vite build

# ---- OrcaSlicer for server-side slicing (x86_64 only: other platforms get an empty /opt/orca).
# The AppImage's squashfs starts right after its ELF runtime (section header offset + size), so it
# is unpacked directly and runs without FUSE.
FROM debian:trixie-slim AS orca
ARG ORCA_VERSION
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl squashfs-tools && rm -rf /var/lib/apt/lists/*
RUN if [ "$(uname -m)" != "x86_64" ]; then mkdir -p /opt/orca; else curl -fsSL -o /tmp/orca.AppImage \
      "https://github.com/SoftFever/OrcaSlicer/releases/download/v${ORCA_VERSION}/OrcaSlicer_Linux_AppImage_Ubuntu2404_V${ORCA_VERSION}.AppImage" \
    && f=/tmp/orca.AppImage \
    && shoff=$(od -An -t u8 -j 40 -N 8 $f | tr -d ' ') \
    && shentsize=$(od -An -t u2 -j 58 -N 2 $f | tr -d ' ') \
    && shnum=$(od -An -t u2 -j 60 -N 2 $f | tr -d ' ') \
    && unsquashfs -q -o $((shoff + shentsize * shnum)) -d /opt/orca $f \
    && rm $f \
    && cd /opt/orca/resources && rm -rf hms web images i18n handy_models calib tooltip; fi
# Only the command line is used: the GUI's translations, web pages, images, printer error-code
# database, calibration models and tooltips are dropped above.

# WITH_SLICER picks one of these two stages, so a build without the slicer copies nothing.
FROM orca AS orca-true
FROM debian:trixie-slim AS orca-false
RUN mkdir -p /opt/orca
FROM orca-${WITH_SLICER} AS orca-selected

# ---- runtime
FROM python:3.12-slim-trixie
ARG WITH_STEP=true
ARG WITH_SLICER
ARG ORCA_VERSION
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    VAULT_LIBRARY=/library VAULT_DATA=/data VAULT_INBOX=/inbox VAULT_WEB=/app/web
RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY server/requirements.txt ./
# Some packages have no prebuilt wheel for ARM (Raspberry Pi), so a compiler is added there for the
# install and removed after.
RUN arm=false; [ "$(uname -m)" = "x86_64" ] || arm=true; \
    if $arm; then apt-get update && apt-get install -y --no-install-recommends build-essential; fi \
    && pip install --no-cache-dir -r requirements.txt \
    && if [ "$WITH_STEP" = "true" ]; then pip install --no-cache-dir cascadio==0.1.1; fi \
    && if $arm; then apt-get purge -y --auto-remove build-essential && rm -rf /var/lib/apt/lists/*; fi
COPY server/app ./app
COPY --from=web /web/dist ./web
# Libraries OrcaSlicer links against. It runs headless on the command line, but still loads GTK.
RUN if [ "$WITH_SLICER" = "true" ] && [ "$(uname -m)" = "x86_64" ]; then \
      apt-get update && apt-get install -y --no-install-recommends \
        libgtk-3-0t64 libwebkit2gtk-4.1-0 libegl1 libgl1 libglu1-mesa libosmesa6 libgstreamer1.0-0 \
        libgstreamer-plugins-base1.0-0 libsecret-1-0 libsoup-3.0-0 libsm6 libice6 libmspack0t64 \
      && rm -rf /var/lib/apt/lists/*; fi
COPY --from=orca-selected /opt/orca /opt/orca
# The 3D editor's settings list comes from the source of the same OrcaSlicer version.
COPY docker/orca_schema.py /tmp/orca_schema.py
RUN if [ "$WITH_SLICER" = "true" ] && [ "$(uname -m)" = "x86_64" ]; then \
      base="https://raw.githubusercontent.com/SoftFever/OrcaSlicer/v${ORCA_VERSION}/src" \
      && curl -fsSL -o /tmp/Tab.cpp "$base/slic3r/GUI/Tab.cpp" \
      && curl -fsSL -o /tmp/PrintConfig.cpp "$base/libslic3r/PrintConfig.cpp" \
      && python /tmp/orca_schema.py /tmp/Tab.cpp /tmp/PrintConfig.cpp /app/orca_schema.json \
      && rm /tmp/Tab.cpp /tmp/PrintConfig.cpp; fi; rm /tmp/orca_schema.py
COPY docker/entrypoint.sh /entrypoint.sh
COPY docker/ha_options.py docker/ha_discovery.py /app/
COPY slicer/orca/3dvault.py /app/plugins/3dvault.py
# The release version, for Settings and the update check.
COPY homeassistant/3dvault/config.yaml /app/addon-config.yaml
RUN chmod +x /entrypoint.sh && mkdir -p /library /data /inbox
EXPOSE 8000
VOLUME ["/library", "/data", "/inbox"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD curl -fs http://localhost:${VAULT_PORT:-8000}/api/health || exit 1
ENTRYPOINT ["/entrypoint.sh"]
