FROM mcr.microsoft.com/devcontainers/base:bookworm

# FreeCAD release to bake in. The design doc's floor is 1.0; bump these to test another version.
# The Python tag is part of the official AppImage file name.
ARG FREECAD_VERSION=1.1.4
ARG FREECAD_PYTAG=py311

# python3: system Python (3.11 on bookworm) for testing install.sh / the zipapp outside uv.
# xvfb + xauth: the GUI pass (TechDraw PDF, PNG renders) runs under xvfb-run.
# The GL/X/font libraries are what the extracted AppImage expects from the host.
RUN apt-get update && export DEBIAN_FRONTEND=noninteractive \
    && apt-get install -y --no-install-recommends \
        python3 \
        xvfb \
        xauth \
        libgl1 \
        libegl1 \
        libglib2.0-0 \
        libfontconfig1 \
        libdbus-1-3 \
        libxkbcommon-x11-0 \
    && rm -rf /var/lib/apt/lists/*

# FreeCAD from the official AppImage, extracted so it runs without FUSE inside the container.
# This mirrors how the published fcbuild Docker image will get FreeCAD.
RUN set -eux; \
    arch="$(uname -m)"; \
    name="FreeCAD_${FREECAD_VERSION}-Linux-${arch}-${FREECAD_PYTAG}.AppImage"; \
    base="https://github.com/FreeCAD/FreeCAD/releases/download/${FREECAD_VERSION}"; \
    cd /tmp; \
    curl -fsSL -o "$name" "$base/$name"; \
    curl -fsSL -o "$name.sha256" "$base/$name-SHA256.txt"; \
    echo "$(awk '{print $1}' "$name.sha256")  $name" | sha256sum -c -; \
    chmod +x "$name"; \
    "./$name" --appimage-extract >/dev/null; \
    mv squashfs-root /opt/freecad; \
    rm -f "$name" "$name.sha256"; \
    for bin in FreeCADCmd freecadcmd FreeCAD freecad; do \
        if [ -e "/opt/freecad/usr/bin/$bin" ]; then ln -s "/opt/freecad/usr/bin/$bin" "/usr/local/bin/$bin"; fi; \
    done; \
    command -v freecadcmd || command -v FreeCADCmd

# uv manages the project's Python, virtualenv and dependencies.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/
