# fcbuild + FreeCAD, for CI. Build it after `uv run python scripts/build_zipapp.py` has made
# dist/fcbuild.pyz:
#
#   docker build -t fcbuild:dev .
#   docker build --build-arg FREECAD_VERSION=1.0.2 \
#     --build-arg FREECAD_APPIMAGE=FreeCAD_1.0.2-conda-Linux-x86_64-py311.AppImage -t fcbuild:dev-1.0 .
#
# Tags published by the release workflow: <fcbuild version>-freecad<series>, e.g. 0.3.0-freecad1.1,
# plus latest-freecad<series> and (for the default series) latest.
#
# FreeCAD comes from the official AppImage, extracted so it runs without FUSE. The AppImage file
# name differs between releases, so it is passed in whole; every release must publish a
# <name>-SHA256.txt next to it, which the build checks.
FROM debian:bookworm-slim

ARG FREECAD_VERSION=1.1.4
ARG FREECAD_APPIMAGE=FreeCAD_1.1.4-Linux-x86_64-py311.AppImage

# python3 runs fcbuild.pyz. xvfb + xauth: the GUI stage (TechDraw PDF, PNG) runs under xvfb-run.
# The rest are the libraries the extracted AppImage expects from the host.
RUN apt-get update && export DEBIAN_FRONTEND=noninteractive \
    && apt-get install -y --no-install-recommends \
        ca-certificates curl python3 xvfb xauth \
        libgl1 libegl1 libglib2.0-0 libfontconfig1 libdbus-1-3 libxkbcommon-x11-0 \
    && rm -rf /var/lib/apt/lists/*

RUN set -eux; \
    base="https://github.com/FreeCAD/FreeCAD/releases/download/${FREECAD_VERSION}"; \
    cd /tmp; \
    curl -fsSL -o app.AppImage "$base/${FREECAD_APPIMAGE}"; \
    curl -fsSL -o app.sha "$base/${FREECAD_APPIMAGE}-SHA256.txt"; \
    echo "$(awk '{print $1}' app.sha)  app.AppImage" | sha256sum -c -; \
    chmod +x app.AppImage; \
    ./app.AppImage --appimage-extract >/dev/null; \
    mv squashfs-root /opt/freecad; \
    rm -f app.AppImage app.sha; \
    for bin in FreeCADCmd freecadcmd FreeCAD freecad; do \
        if [ -e "/opt/freecad/usr/bin/$bin" ]; then ln -s "/opt/freecad/usr/bin/$bin" "/usr/local/bin/$bin"; fi; \
    done; \
    command -v freecadcmd || command -v FreeCADCmd

COPY dist/fcbuild.pyz /usr/local/bin/fcbuild
RUN chmod 755 /usr/local/bin/fcbuild

# CI runs the container as the runner's uid, so FreeCAD needs a home directory anyone can write.
ENV FCBUILD_FREECAD=/usr/local/bin/freecadcmd \
    HOME=/tmp/fcbuild-home
RUN mkdir -p "$HOME" && chmod 1777 "$HOME"

# Fail the image build, not the first user's run, if either tool cannot start.
RUN fcbuild --version && "$FCBUILD_FREECAD" --version

WORKDIR /work
ENTRYPOINT ["fcbuild"]
CMD ["--help"]
