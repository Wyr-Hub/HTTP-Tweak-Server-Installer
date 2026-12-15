# Connection capacity

Connection settings follow host resources where the engine supports it. The
SSH and TCP/HTTP gateways accept connections without the former 512-connection default.
The DNS router accepts peer sockets without the former 4096-peer default, and
SSH UDP forwarding no longer rejects the 257th flow solely because of its
count. Available CPU, memory, sockets, and bandwidth determine usable capacity.

Generated systemd units use `TasksMax=infinity` and `LimitNOFILE=infinity`.
Linux still applies its kernel ceiling to file descriptors; these settings do
not provide infinite resources or reserve memory for every possible user.

The bundled engines have different configuration and protocol constraints:

| Tunnel | Admission policy and remaining constraints |
| --- | --- |
| SSH, SSH HTTP CONNECT, WS, TLS, WSS | `max_connections: 0` means no configured connection quota. Authentication is required. |
| OpenVPN HTTP/HTTPS/WS/TLS wrappers | No connection-count semaphore in the wrapper. The OpenVPN backend has the constraints below. |
| BHTTP v1/v2 | No additional installer session quota; SSH backend has no default quota. Lane counts and frame sizes are transport settings, not user counts. |
| HCR plain/TLS | The prebuilt engine interprets zero as its small defaults. All three admission settings use its maximum 64-bit integer, 9223372036854775807: connections, total sessions, and sessions per source IP. This removes the practical 32/16 quotas without reserving tables for that many sessions. The binary still has that numeric ceiling. |
| SlowDNS | No installer session quota; the common DNS router and SSH/other backends no longer apply the previous default quotas. |
| Slipstream | The bundled v0.1.1 engine is patched so `--max-connections 0` removes the 256-connection default. Initial hash tables stay small and their entries grow with actual connections. Its internal connection counter is still a 32-bit value. |
| MasterDNS | No additional installer user quota. Streams use the largest supported 16-bit range. **The current engine has 255 session slots per backend instance**, tied to its session-ID table; configuration cannot make this unlimited. Removing that ceiling requires a separately validated engine/protocol change. |
| OpenVPN TCP/UDP, including payload and DNS carriers | OpenVPN requires a numeric `max-clients`; the installer derives it from Linux's `nr_open` resource ceiling, within the engine's 24-bit peer-ID range, instead of retaining its 1024 default. Its finite virtual-IP pool is a separate constraint: the current `/24` networks supply roughly 250 client addresses per instance. Larger populations require an address-pool change and routing review. |
| VLESS, VMess, Trojan, Shadowsocks, SOCKS, HTTP | No additional installer user quota, including shared ports, payload wrappers, and DNS carriers. Transport framing, buffering, and connection cleanup still apply. |
| Hysteria 1/2 | No installer user quota. Per-client incoming stream counts use QUIC's 2^60 representational ceiling instead of a small default. Flow control and transport timeouts still apply. |
| WireGuard | No installer peer-count quota. The installer exports one initial peer; separate simultaneous clients need separate peer keys and addresses. Key/address provisioning is separate from connection admission. |

An existing Apache, nginx, HAProxy, or Squid installation retains its own
worker, connection, descriptor, timeout, and access settings. The installer
does not silently rewrite another service's capacity configuration.

This policy removes configurable small quotas. It does not establish that
every protocol has unlimited capacity, eliminate protocol identifiers or IP
address pools, or certify any user count on a particular VPS. A 2 GiB VM passed
short light-traffic concurrency checks; sustained production capacity requires
measurements with the intended protocol mix, traffic, CPU, and network link.
