#!/bin/sh
# fcbuild installer: installs the single-file fcbuild.pyz, with no package manager involved.
#
#   curl -fsSL https://raw.githubusercontent.com/amura11/fcbuild/main/install.sh | sh
#   curl -fsSL .../install.sh | sh -s -- --version 0.3.0     # pin a version
#   ./install.sh --local                                     # install from a checkout (dev/testing)
#   ./install.sh --uninstall
#
# Layout:  ~/.local/share/fcbuild/<version>/fcbuild.pyz   (one directory per version)
#          ~/.local/bin/fcbuild -> the current version     (switching = moving the symlink)
#
# Environment (mostly for testing):
#   FCBUILD_RELEASES_URL  where releases are served (default: the GitHub releases page)
#   XDG_DATA_HOME         instead of ~/.local/share
#   FCBUILD_BIN_DIR       instead of ~/.local/bin

set -eu

REPO="amura11/fcbuild"
RELEASES_URL="${FCBUILD_RELEASES_URL:-https://github.com/$REPO/releases}"
DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/fcbuild"
BIN_DIR="${FCBUILD_BIN_DIR:-$HOME/.local/bin}"
LINK="$BIN_DIR/fcbuild"
ASSET="fcbuild.pyz"

say() { printf '%s\n' "$*"; }
die() { printf 'install.sh: error: %s\n' "$*" >&2; exit 1; }

usage() {
    cat <<'USAGE'
Usage: install.sh [--version X.Y.Z] [--local] [--uninstall] [--help]

  (no options)       install the latest release
  --version X.Y.Z    install that release instead
  --local            install from this checkout (builds dist/fcbuild.pyz if needed)
  --uninstall        remove the symlink and every installed version
USAGE
}

VERSION=""
MODE="install"
while [ $# -gt 0 ]; do
    case "$1" in
        --version) [ $# -ge 2 ] || die "--version needs a value"; VERSION="$2"; shift ;;
        --version=*) VERSION="${1#--version=}" ;;
        --local) MODE="local" ;;
        --uninstall) MODE="uninstall" ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; die "unknown option: $1" ;;
    esac
    shift
done
VERSION="${VERSION#v}"
case "$VERSION" in
    *[!0-9A-Za-z._+-]*) die "not a valid version: $VERSION" ;;
esac

# The link is ours only if it points into our data directory.
link_is_ours() {
    [ -L "$LINK" ] || return 1
    case "$(readlink "$LINK")" in
        "$DATA_DIR"/*) return 0 ;;
        *) return 1 ;;
    esac
}

if [ "$MODE" = "uninstall" ]; then
    if link_is_ours; then
        rm -f "$LINK"
        say "removed $LINK"
    elif [ -e "$LINK" ] || [ -L "$LINK" ]; then
        say "left $LINK alone: it was not installed by this script"
    fi
    if [ -d "$DATA_DIR" ]; then
        rm -rf "$DATA_DIR"
        say "removed $DATA_DIR"
    fi
    exit 0
fi

# --- requirements: report everything that is missing at once -------------------------------
missing=""
if [ "$MODE" != "local" ] && ! command -v curl >/dev/null 2>&1 && ! command -v wget >/dev/null 2>&1; then
    missing="$missing
  - curl or wget (to download the release)"
fi
if ! command -v python3 >/dev/null 2>&1; then
    missing="$missing
  - python3 3.10 or later (fcbuild.pyz runs on it)"
elif ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
    missing="$missing
  - python3 3.10 or later (found $(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])'))"
fi
if ! command -v sha256sum >/dev/null 2>&1 && ! command -v shasum >/dev/null 2>&1; then
    missing="$missing
  - sha256sum or shasum (to verify the download)"
fi
[ -z "$missing" ] || die "missing requirements:$missing"

fetch() { # fetch URL DESTINATION
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL -o "$2" "$1" || die "download failed: $1"
    else
        wget -q -O "$2" "$1" || die "download failed: $1"
    fi
}

sha256_of() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | awk '{print $1}'
    else
        shasum -a 256 "$1" | awk '{print $1}'
    fi
}

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT INT TERM

# --- get fcbuild.pyz and SHA256SUMS into $TMP ----------------------------------------------
if [ "$MODE" = "local" ]; then
    [ -f "$0" ] || die "--local needs the script to be run from a checkout, not piped"
    ROOT="$(cd "$(dirname "$0")" && pwd)"
    if [ ! -f "$ROOT/dist/$ASSET" ] || [ ! -f "$ROOT/dist/SHA256SUMS" ]; then
        [ -f "$ROOT/scripts/build_zipapp.py" ] || die "$ROOT is not an fcbuild checkout"
        say "building $ASSET from $ROOT"
        if command -v uv >/dev/null 2>&1; then
            (cd "$ROOT" && uv run python scripts/build_zipapp.py) || die "build failed"
        else
            (cd "$ROOT" && python3 scripts/build_zipapp.py) \
                || die "build failed (it needs PyYAML and fastjsonschema; with uv installed it fetches them)"
        fi
    fi
    cp "$ROOT/dist/$ASSET" "$TMP/$ASSET"
    cp "$ROOT/dist/SHA256SUMS" "$TMP/SHA256SUMS"
else
    if [ -n "$VERSION" ]; then
        BASE="$RELEASES_URL/download/v$VERSION"
    else
        BASE="$RELEASES_URL/latest/download"
    fi
    say "downloading $ASSET from $BASE"
    fetch "$BASE/$ASSET" "$TMP/$ASSET"
    fetch "$BASE/SHA256SUMS" "$TMP/SHA256SUMS"
fi

# --- verify --------------------------------------------------------------------------------
expected="$(awk -v name="$ASSET" '$2 == name || $2 == "*" name { print $1 }' "$TMP/SHA256SUMS")"
[ -n "$expected" ] || die "SHA256SUMS has no entry for $ASSET"
actual="$(sha256_of "$TMP/$ASSET")"
[ "$expected" = "$actual" ] || die "checksum mismatch for $ASSET (expected $expected, got $actual); nothing installed"
say "checksum ok"

# --- which version is this? ----------------------------------------------------------------
reported="$(python3 "$TMP/$ASSET" --version 2>/dev/null | awk '{print $2}')" \
    || die "downloaded $ASSET does not run"
[ -n "$reported" ] || die "downloaded $ASSET did not report a version"
case "$reported" in
    *[!0-9A-Za-z._+-]*) die "downloaded $ASSET reported an odd version: $reported" ;;
esac
if [ -n "$VERSION" ] && [ "$MODE" != "local" ] && [ "$reported" != "$VERSION" ]; then
    die "asked for $VERSION but the download is $reported"
fi

# --- refuse to clobber a fcbuild we did not install ----------------------------------------
if { [ -e "$LINK" ] || [ -L "$LINK" ]; } && ! link_is_ours; then
    die "$LINK already exists and was not installed by this script (uv or pip?). Remove it first, or keep using that install."
fi

# --- install: copy then rename, so an interrupted install never leaves a broken file -------
DEST="$DATA_DIR/$reported"
mkdir -p "$DEST" "$BIN_DIR"
cp "$TMP/$ASSET" "$DEST/$ASSET.new"
chmod 755 "$DEST/$ASSET.new"
mv -f "$DEST/$ASSET.new" "$DEST/$ASSET"
ln -s "$DEST/$ASSET" "$BIN_DIR/.fcbuild.$$"
mv -f "$BIN_DIR/.fcbuild.$$" "$LINK"

say "installed fcbuild $reported: $LINK -> $DEST/$ASSET"
case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *) say "note: $BIN_DIR is not on your PATH; add it to run 'fcbuild' directly" ;;
esac
