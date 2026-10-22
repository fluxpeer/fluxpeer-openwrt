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

The LuCI views are in `luci-app-fluxpeer`; the Subnets page includes separate
provider and consumer exit settings and live approval/application status.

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

## Exit policy and fw4 (T-0046)

`fluxpeer.main.exit_mode` is `follow` (default), `on` (local force-on), or
`veto` (refuse provider duty). `follow` applies the control plane's approved
`self_exit` state dynamically. A legacy UCI `exit_node=0` migrates to `follow`,
not to a veto; `exit_node=1` migrates to `on`. Force-on does not grant control
approval or make peers opt in. `fluxpeer.main.use_exit` is `off` by default;
`auto` or a 64-character peer public key explicitly enables consumer full tunnel.
These UCI settings apply to every joined network in the service.

The rpcd `exit` method accepts `mode=on|follow|veto`; old `enabled=true|false`
requests map to `on|follow`. `use_exit` accepts `mode=auto|off|<pubkey>`.
CLI failures are returned before persisting UCI; persistence/restart failures
are also returned (a saved setting can require a retry). Provider and consumer
changes restart the service only when enabled. Status distinguishes control
approval (`interface.self_exit`) from installed NAT (`interface.exit_active`).

The package requires firewall4, flock and jsonfilter. Service preparation creates
one `fluxpeer` zone with exact TUN `network` and `device` lists (no wildcard),
INPUT/OUTPUT ACCEPT scoped to those enrolled devices and FORWARD REJECT. It adds
`fluxpeer -> lan`. Required destination zones must exist or setup fails visibly.
Each member has a device-scoped WAN veto rule; fw4 evaluates rules before zone
forwardings. The IPv4 `fluxpeer -> wan` forwarding exists only while at least
one member is an effective exit; other members remain vetoed. No WAN-to-mesh
forwarding is installed. This prevents a provider in one network from granting
WAN access to another. Stop/uninstall removes package-owned UCI sections and
reloads fw4; service stop also recovers each member's core NAT lease. A serialized
activation gate prevents exiting children from reopening a stopped service.
After reboot, preparation resets persisted exit permissions until core applies a
fresh provider decision.

Core detects `/sbin/fw4` before generic backend selection and invokes the checked
`/usr/libexec/fluxpeer-fw4` helper on effective provider transitions, including
control approval/revocation. It retains **per-interface NAT-only nft tables** and
shared forwarding leases: this reuses tested NAT ownership/recovery without
changing the router's existing WAN masquerade options. It adds no forward ACCEPT
chain on OpenWrt. Ordinary `fw4 reload` preserves both the UCI policy and those
separate NAT tables. Other nft forward-drop policies still cause a visible error;
`firewall_trust_external` cannot bypass this OpenWrt check. Use the packaged
service to prepare the zone before running an OpenWrt exit.

Local checks (no live router):

```sh
python3 test/fw4-contract.py
bash test/luci-check.sh
sh test/hotplug-check.sh
```

`test/fw4-contract.py` executes the actual shell scripts against isolated fixtures,
including concurrent members, reload failures, startup error propagation and
cleanup. `test/fw4-runtime.sh` is the M-C privileged disposable-container test for
`openwrt/rootfs:aarch64_generic-23.05.5`, with the current core binary and package
files installed, ubusd running, and ip-full/ping available. Set
`FLUXPEER_FW4_DISPOSABLE=1` only inside that dedicated container. It uses veths and
network namespaces, proves rejection before exit enablement, NAT and forwarding
after enablement and fw4 reload, then checks cleanup. It does not enroll a node.
The runtime test and LuCI browser rendering have not been run for this patch;
M-C QA owns that proof. Route-advertisement and multi-membership UI work remains
in T-0047/T-0048.
