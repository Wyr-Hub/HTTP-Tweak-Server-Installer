# Validation

## Resource capacity update (2026-12-19)

Fresh OpenVPN installs now use separate `/16` address pools for TCP, UDP and
alternate listeners. `--openvpn-subnet SERVICE=CIDR` accepts private `/16`
through `/24` networks, rejects overlaps with managed networks and host routes,
and persists the choice across reload/update. Existing settings without a
subnet override retain the original `/24` pools. Network and NAT units use the
same selected subnet as the OpenVPN daemon.

The Soar host adapter raises 8192 sessions to the pinned engine's maximum
supported 32,768, raises 128 streams per session to 256, and replaces the
16,384 total-stream quota with the largest host integer. It retains the wire
protocol, identity, fixed backend, idle cleanup and amplified-answer budget.

Local validation: all 30 installer regressions passed; SSH and relay Go suites
passed with `-race`. The Soar adapter passed `-race`, including checked echo on
129 simultaneous streams and identity/destination policy checks. The rebuilt
Linux amd64 Soar artifact is pinned in its separate manifest. The distributed
archive and SHA-256 were rebuilt and checked against the source/manifests.

The main `HTTP-Tweak-Server` installer received the corresponding admission
policy, a patched Slipstream artifact, updated HCR and QUIC settings, and
larger fresh OpenVPN pools. Its 212 Python checks completed without failures
(one skip); 36 BHTTP checks and the affected Go race suites passed, including
513 live BHTTP sessions/connections from one IP.

No production deployment or sustained server-load measurement was performed
for this change. See [CAPACITY.md](CAPACITY.md) for remaining engine bounds.

## Soar integration (2026-12-19)

The installer regression suite now has 29 passing checks. Soar's pinned host
adapter and both DNS router variants pass their Go race tests. In a disposable
Debian 12 amd64 VM, a real package installation started all eight Soar routes.
SSH, VLESS, VMess, Trojan, Shadowsocks, SOCKS and HTTP authenticated and forwarded
checked HTTP content over both TCP-only and UDP-only DNS. OpenVPN passed TUN
forwarding and source-NAT checks to a second isolated network in both modes.
Changing and restoring the shared DNS port, verifying all twelve installed
engines, and reinstalling preserved the Soar identity and active routes.

Reproduce the Soar data-plane check after installing `--tunnels soar`:

```sh
python3 tools/build_mobile_probes.py --output /private/path/probes
# Transfer soar-client and the three smoke_*.py scripts to the disposable VM.
python3 smoke_soar.py --disposable-vm --soar-client /private/path/soar-client
```

The VM needs `python3-paramiko`, OpenVPN, iproute2, iptables and curl. Pass
`--dns-port PORT` for a non-default DNS listener. The test creates isolated
client/egress namespaces and removes them afterward. `smoke_all_tunnels.py`
now requires the 64-route selection and `--soar-client` for complete runs.
Earlier release results below describe the older route sets.

## v0.2.8 resource admission (2026-12-16)

The installer removes the small default admission quotas from its SSH engine,
shared gateway, HTTP/TLS wrappers, DNS router, and SSH UDP forwarding. HCR's
three count settings use its maximum supported integer; zero would restore
the old defaults. Slipstream v0.1.1 is rebuilt with the distributed patch so
zero disables its 256-connection quota while keeping initial hash tables small.
Systemd task limits are removed and descriptor limits follow Linux's ceiling.
OpenVPN's required numeric client limit follows that same kernel ceiling.
Hysteria incoming streams and MasterDNS streams use their protocol ranges.

The updated archive upgraded the v0.2.7 disposable Debian 12 installation with
all 56 routes selected. All 56 services were active; running processes received
1048576 file descriptors and unlimited systemd tasks on this fixture. Existing
nginx and Squid processes predated the upgrade archive and their websites and
restricted CONNECT listeners stayed available. All eleven engine checksums
were verified before packaging.

| Check | Result |
| --- | --- |
| Installer regression suite | 25 tests passed. |
| Go SSH and relay suites | Passed with the race detector, including 513 simultaneous SSH/backend and shared-gateway admissions, 257 SSH UDP flows, and zero-limit DNS peer behavior. In-memory listeners avoid dependence on the development host's descriptor limit. |
| Slipstream source validation | 67 Rust tests passed, including interoperability tests, followed by strict workspace Clippy and formatting checks. A fallback-expiry test race was corrected by receiving the pending reply before forcing the idle timestamp. An equivalent early-return expression was adjusted for the current Clippy rule. |
| Slipstream QUIC contexts | Native and packaged Linux C regression probes created 257 contexts with the unlimited policy and small initial tables. |
| HCR concurrency | 40 simultaneous authenticated SSH sessions from one IP, each with two TCP forwarding channels, carried checked payloads without errors. This crosses both old 16-per-IP and 32-total defaults. |
| Complete data-plane regression | Both mobile BHTTP/HCR cores; SSH; direct/payload/shared Xray routes; all 24 DNS carrier/backend routes; OpenVPN TCP/UDP and DNS TUN/NAT; Hysteria 1/2; WireGuard; and the 12 VLESS/VMess/Trojan WS/HTTPUpgrade/gRPC/XHTTP combinations passed again with the updated engines. |
| nginx and Squid | SSH WS/TLS/WSS and CONNECT forwarding, OpenVPN WS/TLS/WSS/CONNECT TUN traffic and NAT, password rejection, and restricted Squid destinations passed. |

This is not a claim of literally unlimited capacity or a production load
rating. [CAPACITY.md](CAPACITY.md) records remaining engine/protocol bounds:
MasterDNS has 255 session slots per backend instance, current OpenVPN address
pools are `/24`, and separate WireGuard clients need unique peer keys and
addresses. Existing Apache/nginx/HAProxy/Squid capacity settings remain under
their owner's control. Physical devices, carrier networks, Internet throughput,
and sustained production load were not tested by this update.

## v0.2.7 complete app tunnel coverage and Apache (2026-12-15)

The shared Android/iOS connection contract was compared with both apps'
embedded copies and with the installer catalog. The bundle now includes
BHTTP/HCR and every DNS backend in that contract: 56 selectable routes in all.
All 56 were installed and started together in the disposable Debian 12 amd64
systemd VM. Updating from v0.2.6 through its existing `update` command succeeded;
verification and reinstall checked all eleven packaged engines.

| Area | Data-plane checks passed |
| --- | --- |
| BHTTP v1 and v2 | Compiled probes using the Android and iOS streamtransport sources authenticated SSH and fetched HTTP through SSH forwarding. Both app implementations rejected wrong passwords in both versions. |
| HCR plain and TLS | Both app implementations authenticated SSH and fetched HTTP in plain and verified TLS modes. Wrong passwords were rejected. iOS used its reviewed Go TLS overlay. |
| Direct SSH and HTTP CONNECT | SSH forwarding, the fixed local SSH gateway, and the existing restricted Squid worked. |
| Direct Xray and payload wrappers | VLESS, VMess, Trojan, Shadowsocks, SOCKS, and HTTP carried HTTP traffic directly and through each HTTP/HTTPS payload wrapper. |
| Shared Xray | VLESS/VMess/Trojan WS, TLS, and WSS profiles carried HTTP traffic through nginx and through Apache with HAProxy TLS passthrough. |
| Xray network options | VLESS/VMess/Trojan each passed WS, HTTPUpgrade, gRPC, and XHTTP tests with generated server/client settings. |
| SlowDNS, Slipstream, MasterDNS | Each carrier passed authenticated SSH, OpenVPN TCP TUN traffic with forwarding/NAT, and VLESS/VMess/Trojan/Shadowsocks/SOCKS/HTTP traffic. All 24 carrier/backend routes were exercised. |
| OpenVPN direct TCP and UDP | Authentication, TUN traffic, forwarding, and NAT passed. |
| Hysteria 1 and 2 | Authenticated HTTP forwarding passed using the exported certificate policy. |
| WireGuard | The exported peer established a tunnel and carried HTTP through the server and through NAT to a separate test network. |
| Apache HTTP and HTTPS directly on 80/443 | SSH/OpenVPN WS and WSS passed; OpenVPN carried TUN traffic and NAT. Shared Xray WS/WSS passed using Apache's certificate and hostname for WSS. Existing HTTP/HTTPS sites stayed reachable. |
| Apache with HAProxy on shared TLS 443 | SSH/OpenVPN WS/TLS/WSS, shared Xray WS/TLS/WSS, password rejection, Squid, and existing websites passed. Reinstall preserved the Apache and Squid PIDs. |

Apache tests used Apache 2.4.72 and HAProxy 2.6.12. The configurations were
drawn from [APACHE.md](APACHE.md); nginx uses [NGINX.md](NGINX.md).
Ordinary Apache HTTP proxying supports WS/WSS, while raw VPN TLS on shared
443 uses the documented TCP frontend. BHTTP/HCR and native UDP have dedicated
listeners. No claim is made that every tunnel fits through an HTTP-only proxy.

The regression suite passes 24 tests, including comparisons of the apps'
contracts, every carrier/backend dependency, all-route rendering, upgrade port
defaults, both binary manifests, and tampered/missing stream engines.

The SSH engine also has a regression for a partial SSH greeting coalesced with
the HTTP upgrade headers. The previous engine discarded `S`/`SS`/`SSH` fragments,
which could cause an intermittent version-string overflow. The fixed engine
preserves every byte after the final HTTP header, including split payloads.
The focused test fails against the previous engine and passes with the fix;
the SSH Go suite also passes.

The rebuilt engine passed 36 consecutive WS/WSS authentication, forwarding,
and wrong-password checks with a Go SSH probe, plus another 36 with Paramiko.
An unrelated probe lifecycle issue was identified with a packet capture:
Paramiko's TLS reader could outlive its socket and emit TLS bytes into a reused
descriptor. The probe now shuts down the connection and joins its reader before
opening the next socket. Both clients then completed the repeated checks.

Reproducible development probes are in `tools/build_mobile_probes.py`,
`tools/mobile_stream_probe.go`, `tools/smoke_all_tunnels.py`,
`tools/setup_disposable_apache.py`, and `tools/smoke_apache_only.py`.
They use disposable VM services, temporary clients, and isolated client/target
networks. The Apache fixture scripts require the test VM hostname before
changing frontend configuration.

These are server data-plane and shared mobile-core interoperability tests.
Physical Android/iOS app testing, carrier-network behavior, public DNS
delegation, and Internet throughput were not measured in this VM.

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
