#!/bin/sh
# SPDX-License-Identifier: BSD-3-Clause
# Build the exact locked core checkout; no tool installation or network services.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
CORE=${FLUXPEER_CORE:-$ROOT/../fluxpeer}
BUILD=${FLUXPEER_BUILD_DIR:-$ROOT/.build}
BINARIES=${FLUXPEER_BINARIES:-$ROOT/dist/binaries}
: "${ZIG_DIR:?Set ZIG_DIR to the verified Zig 0.13.0 directory}"
: "${ZIGBUILD_DIR:?Set ZIGBUILD_DIR to cargo-zigbuild 0.23.0 bin directory}"
export PATH="$ZIGBUILD_DIR:$ZIG_DIR:$PATH"
[ "$("$ZIGBUILD_DIR/cargo-zigbuild" --version)" = "cargo-zigbuild 0.23.0" ] || { echo 'cargo-zigbuild 0.23.0 is required' >&2; exit 1; }
[ "$(zig version)" = 0.13.0 ] || { echo 'Zig 0.13.0 is required' >&2; exit 1; }
export CARGO_TARGET_DIR="$BUILD/target"
# The toolchain names may be dated rustup aliases, but record exact versions.
STABLE=${FLUXPEER_STABLE_TOOLCHAIN:-stable}
NIGHTLY=${FLUXPEER_NIGHTLY_TOOLCHAIN:-nightly}
mkdir -p "$BINARIES/aarch64_generic" "$BINARIES/mipsel_24kc"
cd "$CORE"
[ -z "$(git status --porcelain)" ] || [ "${FLUXPEER_REVIEW_BUILD:-0}" = 1 ] || { echo 'core checkout must be clean (or set FLUXPEER_REVIEW_BUILD=1 for an audit snapshot)' >&2; exit 1; }
{
	git rev-parse HEAD
	git diff --binary | shasum -a 256
	rustc +"$STABLE" --version
	rustc +"$NIGHTLY" --version
	zig version
	"$ZIGBUILD_DIR/cargo-zigbuild" --version
} > "$BINARIES/toolchain.txt"
cargo +"$STABLE" zigbuild --locked --profile release-min --target aarch64-unknown-linux-musl -p fluxpeer
cp "$CARGO_TARGET_DIR/aarch64-unknown-linux-musl/release-min/fluxpeer" "$BINARIES/aarch64_generic/fluxpeer"
RUSTFLAGS='-C link-arg=-msoft-float' \
CFLAGS_mipsel_unknown_linux_musl=-msoft-float CXXFLAGS_mipsel_unknown_linux_musl=-msoft-float \
cargo +"$NIGHTLY" zigbuild --locked -Z build-std=std,panic_abort --profile release-min --target mipsel-unknown-linux-musl -p fluxpeer
cp "$CARGO_TARGET_DIR/mipsel-unknown-linux-musl/release-min/fluxpeer" "$BINARIES/mipsel_24kc/fluxpeer"
