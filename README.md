# fluxpeer-openwrt

OpenWrt subnet-router package for [fluxpeer](https://github.com/fluxpeer).

It registers an OpenWrt router as a **subnet router** on a fluxpeer mesh: the
router joins the mesh via an invite enrollment, advertises one or more of its LAN
subnets, and bridges the whole site onto the network — so every device behind the
router is reachable over the mesh without installing anything on each device.

## Components

- **Package Makefile** — installs a prebuilt `fluxpeer` binary into
  `/usr/sbin/fluxpeer`. Pass `FLUXPEER_PREBUILT=/path/to/fluxpeer` when building
  in an OpenWrt SDK.
- **procd service** — `/etc/init.d/fluxpeer` runs
  `fluxpeer up --config-dir /etc/fluxpeer` when `fluxpeer.main.enabled=1`.
- **UCI defaults** — `/etc/config/fluxpeer` stores service enablement, the
  control URL, log level, and advertised subnet placeholders.
- **rpcd backend** — `/usr/libexec/rpcd/fluxpeer` exposes status, enrollment,
  service control, advertised subnet, route, log, exit-node, and self-test
  methods for the later LuCI UI.

LuCI UI assets are intentionally not included here; they are tracked by the
follow-up UI task.

## Build

From an OpenWrt buildroot or SDK with this repository added as a feed/package
source:

```sh
make package/fluxpeer/compile FLUXPEER_PREBUILT=/absolute/path/to/fluxpeer
```

The package expects the supplied binary to already target the router
architecture, for example the aarch64-musl static binary produced by the
fluxpeer build smoke.

## License

BSD-3-Clause. See [LICENSE](LICENSE).
