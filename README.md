# fluxpeer-openwrt

OpenWrt subnet-router agent for [fluxpeer](https://github.com/fluxpeer).

It registers an OpenWrt router as a **subnet router** on a fluxpeer mesh: the
router joins the mesh via an invite enrollment, advertises one or more of its LAN
subnets, and bridges the whole site onto the network — so every device behind the
router is reachable over the mesh without installing anything on each device.

## Components

- **Agent** — joins the mesh, maintains the node session, and installs the
  split-tunnel routes for the advertised subnets.
- **LuCI UI** — a web page in the OpenWrt admin interface to enroll the router,
  pick which subnets to advertise, and view status.
- **Multi-arch packaging** — `.ipk` packages built for the common OpenWrt target
  architectures.

_Implementation in progress._

## License

BSD-3-Clause. See [LICENSE](LICENSE).
