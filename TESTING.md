# Validation

## v0.2.5 shared-port defaults

The Debian 12 install selected all 42 routes without a shared-port flag.
The standard SSH and OpenVPN WebSocket profiles used 80/TCP. The OpenVPN TLS
and WSS profiles and SSH TLS/WSS used 443/TCP. Direct OpenVPN used 1194/TCP
and 1194/UDP. SSH, OpenVPN, VLESS, VMess, and Trojan connected on the shared
listeners. The preview and wizard also showed the new defaults.

An upgrade from v0.2.4 kept a custom OpenVPN port and the existing dedicated
profiles. A fresh install could add a custom port and turn sharing off.
Regression tests also covered choosing a dedicated setup, IPv4-based SNI names,
and duplicate ports. Physical iOS and Android retesting is pending.

## v0.2.4 installer validation

The v0.2.4 installer ran on a Debian 12 x86-64 systemd VM. All 42 routes
started together with shared ports enabled. A fresh OpenVPN install listened
on 1194/TCP and 1194/UDP. Updating an existing install kept its saved alternate
ports and client profiles.

| Area | Checks passed |
| --- | --- |
| SSH | Password-authenticated forwarding with OpenSSH. The SSH banner reached clients over WebSocket, TLS, WSS, and both HTTP CONNECT ports. |
| OpenVPN | Client connections over TCP and UDP, plus dedicated and shared HTTP/WebSocket, TLS, and WSS routes. |
| Xray | Traffic through direct, HTTP-payload, and HTTPS-payload routes for VLESS, VMess, Trojan, Shadowsocks, SOCKS, and HTTP. Shared WS, TLS, and WSS also passed for VLESS, VMess, and Trojan. |
| Hysteria and WireGuard | HTTP traffic through Hysteria 1 and 2. A WireGuard peer completed its handshake and passed data. |
| DNS tunnels | SlowDNS, Slipstream, and MasterDNS each carried SSH, OpenVPN, VLESS, and VMess. |
| Port validation and recovery | Duplicate TCP ports, invalid port values, unknown selections, and invalid shared TLS names were rejected. A port occupied by another process triggered rollback. Concurrent configuration commands both retained their changes. |
| Credentials and maintenance | Password rotation rejected the previous password. Exports had private permissions and an existing export directory was protected. A modified bundle binary failed checksum verification. Repair restored a damaged installed binary, and reinstall restarted all 42 routes. |

The HTTP proxy tests found an ALPN mismatch. The generated configuration now
selects HTTP/1.1 for the HTTP proxy. The direct proxy and both payload routes
passed after the fix, and a request without credentials was rejected.

The installer regression tests passed, as did the Go race suites for SSH, the
DNS dispatcher, and the transport relay. Physical iOS and Android client tests
are pending device availability.
