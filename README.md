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
M-C QA owns that proof. The multi-membership UI/config lifecycle remains in T-0048.

## Device route requests (T-0047)

The Subnets page reads live route approval state from control. Advertising submits
an unapproved request; only an administrator can approve it. A device can withdraw
its pending prefixes; approved prefixes display “Administrator removal required”
and remain unchanged if the device attempts withdrawal (HTTP 409). Re-advertising
an existing prefix preserves its approval and creates no duplicate.

Native commands read the selected membership's enrolled device ID, control URL
and device token from its confined config file, including legacy `node.json`:

```sh
fluxpeer node advertise 192.168.8.0/24 --iface fp0 --config-dir /etc/fluxpeer
fluxpeer node routes --iface fp0 --config-dir /etc/fluxpeer
fluxpeer node unadvertise 192.168.8.0/24 --iface fp0 --config-dir /etc/fluxpeer
```

These commands need no running tunnel. They print JSON containing `iface`,
`device_id`, `control` and current `routes` (`prefix`, `approved`, route/device IDs),
never the credential. Requests have a 10-second overall deadline. A missing device
token requires re-enrollment; no administrator/environment credential is inherited.
An older control without the device advertisement API returns an error.

rpcd `advertise`/`unadvertise` accepts `prefix` and `iface`; `routes` and the legacy
`subnets` alias accept `iface`. An omitted iface is accepted only for a single
local membership. A caller-supplied device ID is never authority. CLI/control
failures return `ok:false`, and no route operation writes UCI. LuCI shows actual
pending/approved state; a failed request remains visible instead of turning into
an empty list or reloading away its error. Local provider controls remain usable
when control route reads fail. Multi-member selection is the next task, T-0048.
Node status also exposes `interface.device_id` and `interface.control`, retaining
`control_server` for existing clients.

Local contract tests:

```sh
python3 test/route-contract.py
node test/luci-routes.js
```

The first uses isolated CLI/UCI fixtures; the second executes the shipped LuCI
view with RPC/DOM fixtures. These do not prove browser rendering or router traffic.

## Multiple memberships and status

LuCI Join uses `fluxpeer node member join --token TOKEN --name NAME
--config-dir /etc/fluxpeer`. It reserves a private, exclusive
`/etc/fluxpeer/<iface>.json` before enrollment and never overwrites another
membership or falls back to a working-directory file. Joining saves credentials
without starting a tunnel. Existing `node.json` is supported in place: its
`tun_name` reserves that interface, so the next join gets another slot. No
credential migration or re-enrollment is required.

Each new membership has a UCI `membership` section named `member_<iface>` with
an `iface` option. Credentials remain only in the private native config file.
The native inventory remains authoritative, including legacy configurations
without a corresponding UCI section.

RPC `up`, `down` and `leave` take `iface`. It may be omitted only when exactly
one membership exists. Down stops the selected member through the authenticated
local daemon and keeps its credentials and UCI section. Leave waits for that
member's teardown, removes its config/log/failure snapshot and its UCI section,
and removes only its fw4 registration. The other members keep running. Leave
is local removal; it does not revoke the device on control.

Up connects the selected member in a running daemon. If the service has never
been enabled, Up enables/starts the service, which initially starts all enrolled
members as before. An ordinary service restart or boot also starts all saved
members; Down is a session disconnect, not a persistent autostart veto. A removed
member cannot be restored by Up or a service restart. New members are registered
with fw4 before Up, and a removed member's WAN veto/device binding is forgotten
without changing another member's exit permission.

Native `fluxpeer node member status --config-dir /etc/fluxpeer` and rpcd status
return one object with `ok`, `joined`, and `status: [...]`. Each array item has
`interface.name`, `interface.device_id`, `interface.control`, `interface.up`,
and `peers`. Saved but disconnected members remain visible; `joined` describes
saved membership, not whether a socket happens to exist. Overview and Subnets
render every member separately and send its iface with lifecycle/route actions.
Errors remain visible instead of reloading into a false successful state.

`fluxpeer show --json` now always prints one JSON array, including `[]` when
there are no status endpoints and a one-element array with `--iface`. Consumers
of the old single-object output must read the array. Invalid/unreachable status
endpoints fail visibly; JSON is printed only after the complete snapshot is
collected. The rpcd membership inventory additionally includes disconnected
members which have no status endpoint.

Native enrollment and IPC operations have deadlines. Offline Down/Leave require
exclusive ownership of the daemon endpoint and refuse an independently running
member. A failed teardown keeps credentials. Errors after native removal (for
example UCI commit or fw4 reload failure) explicitly report the remaining cleanup;
they do not claim a successful leave. Inspect the reported iface and repair the
remaining UCI/firewall state before retrying enrollment with that interface.

Local regression fixtures (no real nodes or router changes):

```sh
python3 test/membership-contract.py
node test/luci-membership.js
node test/luci-routes.js
```

Live multi-network enrollment, procd lifecycle and fw4 packet behavior remain
part of M-C router QA.
