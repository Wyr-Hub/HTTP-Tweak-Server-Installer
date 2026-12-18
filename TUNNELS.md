# Android/iOS tunnel coverage

The installer follows the apps' shared connection contract. `--tunnels all`
selects 64 server routes. A route can supply multiple client settings, such as
BHTTP versions, HCR modes, Xray networks, or shared-port profiles.

| Android/iOS selection | Installer selection |
| --- | --- |
| SSH Default | `ssh`; `ssh-ws`, `ssh-tls`, `ssh-proxy` for payload/TLS/proxy methods |
| SSH BHTTP | `bhttp` (v1 and v2) |
| SSH HCR | `hcr` (`hcr_v1` and `hcr_v1_plain`) |
| SSH SlowDNS/Slipstream/MasterDnsVPN/Soar | `slowdns-ssh`, `slipstream-ssh`, `masterdns-ssh`, `soar-ssh` |
| OpenVPN TCP | `openvpn-tcp`; `openvpn-ws`, `openvpn-wss`, `openvpn-tls` for payload/TLS methods |
| OpenVPN UDP | `openvpn-udp` |
| OpenVPN TCP with a DNS carrier | `slowdns-openvpn`, `slipstream-openvpn`, `masterdns-openvpn`, `soar-openvpn` |
| V2Ray VLESS/VMess/Trojan | `vless`, `vmess`, `trojan` |
| V2Ray Shadowsocks/SOCKS/HTTP | `shadowsocks`, `socks`, `http` |
| Any of those six Xray protocols with a DNS carrier | `<carrier>-<protocol>`; use `shadowsocks` for the apps' `ss` variant |
| Xray outer HTTP/HTTPS payload | `<protocol>-payload`, `<protocol>-payload-tls` |
| V2Ray Hysteria2 | `hy2` |
| V2Ray WireGuard | `wireguard` |
| UDP Hysteria | `hy1` |

Each DNS carrier has all eight backends: `ssh`, `openvpn`, `vless`, `vmess`,
`trojan`, `shadowsocks`, `socks`, and `http`. Xray's inner network options
(`tcp`, `ws`, `httpupgrade`, `grpc`, `xhttp`) are configured with
`--xray-network` and `--xray-path`; these are not separate installer selections.
The exported profile gives the credentials and TLS policy for each route.

The app's Payload/Proxy/TLS methods describe client-side layers. They do not
mean that every combination needs another server process. A forward proxy
such as Squid must permit the selected fixed VPN endpoint, and a web frontend
must support the selected wire protocol. SSH authentication and VPN encryption
still apply after entering the local tunnel service.

Retired FastDNS and UDP Custom are not current Android/iOS tunnel selections
in the shared contract and are not reintroduced as unrelated server services.

## Existing web frontends

Use [NGINX.md](NGINX.md) or [APACHE.md](APACHE.md) for coexistence. These guides
preserve existing sites and leave Squid configuration under administrator
control. Native UDP and the BHTTP/HCR record protocols require their own
listeners. A server exposing only TCP/80, TCP/443, and Squid/8080 cannot carry
all native UDP transports without opening the relevant UDP listeners.
