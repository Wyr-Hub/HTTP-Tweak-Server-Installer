# Validation

## nginx coexistence (2026-12-15)

The updated bundle was installed in a disposable Debian 12 amd64 systemd VM
with nginx 1.22.1, Squid 5.7, and OpenVPN 2.6.14. nginx already owned TCP/80
and TCP/443, and Squid owned TCP/8080. The installer created local shared
listeners on 127.0.0.1:18080/18443 without restarting either existing process.
The frontend used the configuration examples in [NGINX.md](NGINX.md).

| Check | Result |
| --- | --- |
| SSH WebSocket, TLS, and WSS through nginx | Password authentication and HTTP traffic through an SSH forwarding channel passed; server host keys were verified. |
| SSH through HTTP CONNECT | The built-in gateway and existing Squid both carried authenticated SSH forwarding. A different CONNECT destination still reached only the built-in SSH service. |
| OpenVPN WebSocket, TLS, and WSS through nginx | Exported profiles authenticated, established TUN interfaces, and carried HTTP traffic. |
| OpenVPN through Squid | CONNECT to the local OpenVPN backend authenticated and carried TUN traffic. |
| VPN forwarding and NAT | A client network namespace reached a separate target network through TUN. The target observed the server's masqueraded address. This passed for all four OpenVPN transports above. |
| Authentication failures | Wrong SSH and OpenVPN passwords were rejected. |
| Squid destination restrictions | The test Squid ACL allowed only 127.0.0.1:2222/19194. Other hosts and other local destination ports returned 403. These ACLs belong to the test fixture; the installer does not manage existing Squid ACLs. |
| Existing websites | HTTP and HTTPS sites remained reachable alongside the VPN routes. |

The Python regression suite passes 17 tests covering default listeners, saved
settings, configurable gateway addresses and ports, profile exports, validation,
and occupied backend sockets. A separate native nginx smoke test passed all
five HTTP paths, nine TLS SNI routes, WSS, and existing website fallback with
fixture backends; that smoke test does not establish native Xray sessions.

Run the regression suite from the source repository:

```sh
python3 -m unittest discover -s tools -p 'test_*.py' -v
```

The source also includes `tools/smoke_nginx.py` for nginx routing and
`tools/smoke_nginx_vpn.py` for authenticated VPN traffic in a prepared disposable
Linux VM. The VPN test requires the installed bundle, the documented nginx
frontend, Squid ACLs for the local SSH/OpenVPN backends, and Debian packages
`python3-paramiko openvpn curl iproute2`. It creates temporary client and target
network namespaces and removes them on exit:

```sh
sudo python3 tools/smoke_nginx_vpn.py --disposable-vm
```

The transport adapter uses the exported HTTP Tweak payload with raw protocol
bytes after the upgrade, matching the app's payload transport. Physical
Android/iOS client testing is still pending. The NAT check used isolated local
networks rather than a public Internet endpoint.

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
