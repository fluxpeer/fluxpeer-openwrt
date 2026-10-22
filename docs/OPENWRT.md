<!-- SPDX-License-Identifier: BSD-3-Clause -->
# fluxpeer on OpenWrt

The build recipes and historical test matrix below capture the 2026-06-24
baseline. Current integration and release instructions are in the
[README](../README.md#release-feeds-and-firmware-t-0049).

T-0049 (2026-10-22) adds two architecture IPK feeds, checksums, source license
checks, and pinned Cudy TR3000 v1 / Newifi D2 ImageBuilder preparation. Both
release-min binaries now pass offline QEMU version/join-preflight checks from
the packaged IPKs, including MIPS 24Kc. Both feeds pass real opkg offline archive
installation with dependency metadata fixtures. This supersedes the historical
MIPS runtime deferral below for CLI smoke only; hardware, full firmware builds
and packet forwarding remain M-C validation work.

## Architecture And Design

fluxpeer for OpenWrt is packaged as the normal `fluxpeer` single binary plus
router integration files. There is no separate router agent.

The router role is a mesh subnet router:

1. The router joins a mesh with an invite token (`fp://join/...`).
2. The router runs `fluxpeer up --config-dir /etc/fluxpeer` under procd.
3. Local LAN prefixes are advertised to the control plane.
4. Admin approval gates the route before remote mesh clients can reach the LAN.
5. LuCI talks to a small rpcd backend, which in turn calls `/usr/sbin/fluxpeer`
   and UCI.

The T-0046 implementation (2026-10-22) selects the fw4 backend when `/sbin/fw4`
is installed. The package manages a `fluxpeer` zone, LAN forwarding and per-member
WAN vetoes; effective exits enable WAN forwarding dynamically. Core retains
per-interface NAT-only nft tables and forwarding leases, and installs no competing
forward ACCEPT chain. See [current policy and tests](../README.md#exit-policy-and-fw4-t-0046).
Historical verification below predates this change; live M-C validation is pending.

OpenWrt package layout:

- `package/fluxpeer/Makefile` installs a prebuilt `fluxpeer` binary to
  `/usr/sbin/fluxpeer`.
- `files/etc/init.d/fluxpeer` is a procd service.
- `files/etc/config/fluxpeer` stores `enabled`, `control_url`, `log_level`, and
  `advertise_subnet`.
- `files/usr/libexec/rpcd/fluxpeer` exposes `status`, `join`, `leave`, `up`,
  `down`, `subnets`, `advertise`, `unadvertise`, `routes`, `exit`, `use_exit`, `log`, and
  `selftest`.
- `luci-app-fluxpeer` provides client-side LuCI views for Overview and Subnets.

## Build Recipes

The workspace package for the single binary is `fluxpeer` under
`code/fluxpeer/fluxpeer-bin`.

Use a large `CARGO_TARGET_DIR`; do not use `/tmp` for build-std or multi-arch
builds, since a `/tmp` tmpfs can be exhausted by multi-arch target output. Point
`CARGO_TARGET_DIR` at a directory on a roomy filesystem (e.g. under `$HOME`).

### aarch64 musl

Verified on a Linux build host with `cargo-zigbuild 0.23.0` and Zig 0.13.0:

```sh
export PATH=/tmp/zig-x:$HOME/.cargo/bin:$PATH
export CARGO_TARGET_DIR=/tmp/fp-aarch64
cargo zigbuild --release --target aarch64-unknown-linux-musl -p fluxpeer
```

For router images where flash footprint matters, use the size-focused profile
instead of default release:

```sh
export PATH=/tmp/zig-x:$HOME/.cargo/bin:$PATH
export CARGO_TARGET_DIR=/tmp/fp-aarch64-min
cargo zigbuild --profile release-min --target aarch64-unknown-linux-musl -p fluxpeer
```

Verified artifact:

- `file`: `ELF 64-bit LSB executable, ARM aarch64, version 1 (SYSV), statically linked, stripped`
- dynamic dependencies: none (`ldd` reported not a dynamic executable)
- size: `10,611,440` bytes, about 11 MB
- OpenWrt smoke: binary ran in `openwrt/rootfs:aarch64_generic-23.05.5`;
  `fluxpeer node keygen` and `fluxpeer fw-selftest` worked.

### mipsel musl, soft-float

`mipsel-unknown-linux-musl` is a tier-3 Rust target. Stable `rustup target add`
does not provide prebuilt std for it. The verified build path uses nightly,
`rust-src`, `build-std`, Zig 0.13.0, and soft-float flags.

Verified on Linux after the portable-atomic fix:

```sh
export PATH=$HOME/zig-linux-x86_64-0.13.0:$HOME/.cargo/bin:$PATH
export CARGO_TARGET_DIR=$HOME/fp-mipsel-target
export RUSTFLAGS="-C link-arg=-msoft-float"
export CFLAGS_mipsel_unknown_linux_musl="-msoft-float"
export CXXFLAGS_mipsel_unknown_linux_musl="-msoft-float"
rustup component add rust-src --toolchain nightly
cargo +nightly zigbuild \
  -Z build-std=std,panic_abort \
  --release \
  --target mipsel-unknown-linux-musl \
  -p fluxpeer
```

For router images where flash footprint matters, use `release-min` with the same
soft-float and build-std setup:

```sh
export PATH=$HOME/zig-linux-x86_64-0.13.0:$HOME/.cargo/bin:$PATH
export CARGO_TARGET_DIR=$HOME/fp-mipsel-target-min
export RUSTFLAGS="-C link-arg=-msoft-float"
export CFLAGS_mipsel_unknown_linux_musl="-msoft-float"
export CXXFLAGS_mipsel_unknown_linux_musl="-msoft-float"
rustup component add rust-src --toolchain nightly
cargo +nightly zigbuild \
  -Z build-std=std,panic_abort \
  --profile release-min \
  --target mipsel-unknown-linux-musl \
  -p fluxpeer
```

The soft-float flags are required so Rust objects and Zig-linked C dependencies
agree on float ABI. Without them, the link path can mix Rust `-msoft-float` with
Zig linker default `-mdouble-float`.

Verified artifact:

- `file`: `ELF 32-bit LSB pie executable, MIPS, MIPS32 rel2 version 1 (SYSV), static-pie linked, stripped`
- size: `14,611,972` bytes, about 14.6 MB / 14M
- runtime smoke: deferred to real hardware or a suitable mipsel OpenWrt runtime
  path. The build side is verified; runtime execution is not yet verified.

Size note: the measured values above are from the default release profile:
aarch64 is about 11 MB and mipsel is about 14.6 MB. Low-flash routers should use
`release-min` and record fresh per-target sizes before broad install guidance.

## Test Matrix

| Level | Scope | Command | Runs on | Verified state |
| --- | --- | --- | --- | --- |
| L1 | Rust regression | `cargo clippy --workspace -- -D warnings` and `cargo test --workspace --exclude fluxpeer-desktop` | Linux x86_64 | Passed after portable-atomic: clippy exit 0, tests 184 passed / 0 failed |
| L2 | Firewall backend | `scripts/e2e-fw-backend.sh` | Linux with root, nft, iptables | Passed: 8 pass / 0 fail; nft and iptables lifecycles; auto-detect picks nft |
| L2 | rpcd backend | `code/fluxpeer-openwrt/test/rpcd-smoke.sh` in `openwrt/rootfs:aarch64_generic-23.05.5` | podman OpenWrt container | Passed: 14 pass / 0 fail |
| L3 | Subnet data plane | `scripts/e2e-subnet-nft.sh` | Linux netns with root and nft | Passed: 9 pass / 0 fail; LAN unreachable before approval and reachable after approval with 0% loss |
| L5 | LuCI static | `code/fluxpeer-openwrt/test/luci-check.sh` | host with node | Passed: 12 pass / 0 fail |

Useful local entry point:

```sh
code/fluxpeer/scripts/ci-openwrt.sh
```

The CI helper runs only the subset that is executable on the current machine.
It prints explicit `SKIP` lines for missing tools, missing root privileges,
missing containers, or disabled heavyweight cross-build stages.

Optional heavyweight stages:

```sh
CI_OPENWRT_AARCH64=1 code/fluxpeer/scripts/ci-openwrt.sh
CI_OPENWRT_MIPSEL=1 code/fluxpeer/scripts/ci-openwrt.sh
```

Those stages require `cargo-zigbuild`, Zig, and the relevant Rust toolchain
setup. They are not default local checks.

## Package Build And Install

The OpenWrt package Makefile expects a prebuilt binary:

```sh
make package/fluxpeer/compile FLUXPEER_PREBUILT=/absolute/path/to/fluxpeer
```

The package installs:

- `/usr/sbin/fluxpeer`
- `/etc/init.d/fluxpeer`
- `/etc/config/fluxpeer`
- `/etc/uci-defaults/80-fluxpeer`
- `/usr/libexec/rpcd/fluxpeer`
- `/usr/share/rpcd/acl.d/fluxpeer.json`

Runtime dependencies declared by the package include `kmod-tun`, `nftables`,
`kmod-nft-nat`, `rpcd`, `uci`, `ubus`, `ubusd`, and `ca-bundle`.

Install flow for an SDK-built `.ipk`:

```sh
opkg install /tmp/fluxpeer_*.ipk
/etc/init.d/rpcd reload || /etc/init.d/rpcd restart
```

The package does not enable the service by default. Configure UCI first:

```sh
uci set fluxpeer.main.enabled='1'
uci set fluxpeer.main.control_url='https://control.example'
uci set fluxpeer.main.log_level='info'
uci commit fluxpeer
/etc/init.d/fluxpeer enable
/etc/init.d/fluxpeer restart
```

LuCI entry point:

```text
Network -> fluxpeer
```

Typical use:

1. Open Overview.
2. Paste an invite token and set a router device name.
3. Start the router with Up.
4. Open Subnets.
5. Advertise the local LAN CIDR.
6. Approve the advertised route from the admin/control side.
7. Confirm peer status and diagnostics in Overview.

Notes:

- The rpcd smoke test proves read methods return JSON gracefully when the router
  is not enrolled.
- Browser rendering with a booted OpenWrt LuCI/uhttpd environment is deferred
  beyond the static LuCI check.
- mipsel runtime execution is deferred to a suitable runtime or hardware pass.
