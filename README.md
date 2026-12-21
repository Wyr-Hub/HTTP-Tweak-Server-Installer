# HTTP Tweak Server Installer

Install and manage tunnel servers for the HTTP Tweak apps on a Debian or Ubuntu
x86-64 VPS with systemd. A single installer can set up one
tunnel, a group, or every tunnel included in its downloaded bundle.

## Install

Download the Linux archive and its matching SHA-256 file from the
[latest release](https://github.com/Wyr-Hub/HTTP-Tweak-Server-Installer/releases/latest).
Run these commands on the server after transferring both files.

```sh
set -eu
sha256sum -c httptweak-server-linux-amd64.tar.gz.sha256
tar -xzf httptweak-server-linux-amd64.tar.gz
cd httptweak-server-linux-amd64
sudo ./install.sh
```

The wizard asks for the DNS name or IPv4 address that clients use, the tunnels
to install, and the listening ports. It generates a password and keys for this
server and installs any missing OS packages. Keep your VPS SSH session open
while setting up the tunnels. Open each selected port and transport in your VPS
provider’s firewall.

Preview or run the same installation from a script.

```sh
./install.sh --list
./install.sh --host vpn.example.net --tunnels ssh,openvpn-udp --port ssh=2222 --plan
sudo ./install.sh --host vpn.example.net --tunnels ssh,openvpn-udp --port ssh=2222
```

![Installer preview showing selected tunnels and listening ports](docs/screenshots/installer-setup.png)

### Install from Git

The repository includes the installer, management scripts, all 13 prebuilt
engines, and their checksum manifests. No engine compilation is required.
Install Git first if it is missing, then run:

```sh
set -eu
git clone --branch main --single-branch https://github.com/Wyr-Hub/HTTP-Tweak-Server-Installer.git
cd HTTP-Tweak-Server-Installer
sudo ./install.sh
```

Use `--tunnels all` for the full selection available in the bundle. The
`ssh-family`, `openvpn-family`, `xray`, `slowdns`, `slipstream`, `masterdns`, and `soar`
groups are shortcuts. The `openvpn-payload` group selects HTTP and HTTPS
relays. The `xray-payload` group selects all six Xray protocols over both
plain and TLS-wrapped payloads. Individual DNS routes use names such as
`slowdns-ssh` or `slipstream-openvpn`. A DNS or WebSocket tunnel can create its
backend on loopback automatically. The complete bundle includes 64 routes,
including BHTTP v1/v2 and HCR plain/TLS over SSH. Every DNS carrier offers SSH,
OpenVPN TCP, VLESS, VMess, Trojan, Shadowsocks, SOCKS, and HTTP backends.

Generated OpenVPN listeners do not enable or push the `tcp-nodelay` macro.
Clients use their own configured or built-in TCP behavior. The server's TCP
socket behavior is independent of the client's setting.

### Default ports

These are the incoming ports for a fresh install. Open the ports and transports
for the tunnels you select.

| Tunnel | Selection | Default port |
| --- | --- | --- |
| SSH | `ssh` | 2222/TCP |
| SSH WebSocket / HTTP payload | `ssh-ws` | 80/TCP (shared) |
| SSH HTTP CONNECT | `ssh-proxy` | 3128/TCP and 8080/TCP |
| SSH TLS / WSS | `ssh-tls` | 443/TCP (shared) |
| BHTTP v1 / v2 over SSH | `bhttp` | 8081/TCP |
| HCR plain / TLS over SSH | `hcr` | 8880/TCP |
| OpenVPN TCP | `openvpn-tcp` | 1194/TCP |
| OpenVPN UDP | `openvpn-udp` | 1194/UDP |
| OpenVPN over TLS | `openvpn-tls` | 443/TCP (shared) |
| OpenVPN HTTP payload / WebSocket | `openvpn-ws` | 80/TCP (shared) |
| OpenVPN HTTPS payload / WSS | `openvpn-wss` | 443/TCP (shared) |
| Hysteria 1 | `hy1` | 36713/UDP |
| Hysteria 2 | `hy2` | 443/UDP |
| Xray VLESS | `vless` | 80/TCP (WS), 443/TCP (TLS/WSS), 10001/TCP (dedicated) |
| Xray VMess | `vmess` | 80/TCP (WS), 443/TCP (TLS/WSS), 10002/TCP (dedicated) |
| Xray Trojan | `trojan` | 80/TCP (WS), 443/TCP (TLS/WSS), 8444/TCP (dedicated) |
| Xray Shadowsocks | `shadowsocks` | 8388/TCP and 8388/UDP |
| Xray SOCKS5 | `socks` | 1080/TCP |
| Xray HTTP proxy | `http` | 8118/TCP |
| WireGuard | `wireguard` | 51820/UDP |
| SlowDNS, Slipstream, MasterDNS, Soar | `slowdns`, `slipstream`, `masterdns`, `soar` | 53/UDP and 53/TCP (shared) |

Xray payload routes use these TCP ports.

| Xray base selection | `-payload` (HTTP / WS) | `-payload-tls` (HTTPS / WSS) |
| --- | --- | --- |
| `vless` | 20400 | 20401 |
| `vmess` | 20402 | 20403 |
| `trojan` | 20404 | 20405 |
| `shadowsocks` | 20406 | 20407 |
| `socks` | 20408 | 20409 |
| `http` | 20410 | 20411 |

Preview the ports for all tunnels without installing them.

```sh
./install.sh --host vpn.example.net --tunnels all --plan
```

Choose different ports during setup or pass `--port ssh=2223`. For DNS, use
`--port dns=PORT` to change the shared port. Set `ssh-proxy-alt=0` to disable
the second SSH HTTP CONNECT listener. Upgrades keep saved ports. To adopt the
SSH defaults on an existing server with both SSH routes enabled, run
`sudo httptweak-server configure --port ssh-ws=80 --port ssh-proxy-alt=8080`.

To check the ports in use, run `sudo httptweak-server status` or choose **1**
in the management menu.

### Shared ports 80 and 443

Fresh installs share 80/TCP for HTTP and WebSocket and 443/TCP for TLS and WSS
when you select compatible routes. The gateway routes HTTP by path and TLS by
the client's server name (SNI). Upgrades keep the existing mode and ports.
Choose **9** in the management menu to enable sharing on an existing server.

| Tunnel selection | HTTP or WebSocket path on 80/TCP | TLS or WSS server name on 443/TCP |
| --- | --- | --- |
| SSH (`ssh-ws`, `ssh-tls`) | `/ssh` | `ssh.vpn.example.net` for SSH TLS or WSS |
| OpenVPN (`openvpn-ws`, `openvpn-tls`, `openvpn-wss`) | `/openvpn` | `openvpn-tls.vpn.example.net` or `openvpn-wss.vpn.example.net` |
| Xray VLESS (`vless`) | `/vless` | `vless-tls.vpn.example.net` or `vless-wss.vpn.example.net` |
| Xray VMess (`vmess`) | `/vmess` | `vmess-tls.vpn.example.net` or `vmess-wss.vpn.example.net` |
| Xray Trojan (`trojan`) | `/trojan` | `trojan-tls.vpn.example.net` or `trojan-wss.vpn.example.net` |

```sh
sudo ./install.sh --host vpn.example.net \
  --tunnels ssh,ssh-ws,ssh-tls,openvpn-ws,openvpn-tls,openvpn-wss,vless,vmess
sudo httptweak-server configure --shared-ports
```

Use `--shared-raw` to pick one enabled raw TCP tunnel on port 80. The choices
are `ssh`, `openvpn-tcp`, `vless`, `vmess`, or `trojan`. Use `none` for HTTP
and WebSocket only. Plain TCP clients without an HTTP path are sent to that one
backend. To put multiple TCP tunnels on port 443, use their exported TLS profiles
with their individual SNI names.

The address under `--host` is where clients connect. The installer derives the
SNI names from that hostname or generates names when you supply an IPv4 address.
Use `--shared-domain vpn.example.net` to set a different base. Enter the exported
SNI in the app and trust `shared-tls.crt` where supported. For Xray WS, TLS, and
WSS, import the matching `shared-…-xray.json` profile. On port 80, keep the
routing path when editing the HTTP payload. On port 443, keep the profile's SNI.
If you assign a different port to a shared SSH or OpenVPN route, its standard
profile uses the dedicated port and the `shared-` profile stays available.

Use `--no-shared-ports` during setup or turn the gateway off with
`sudo httptweak-server configure --no-shared-ports`. The dedicated OpenVPN
WebSocket, WSS, and TLS ports are 8082, 8443, and 9443 respectively.
If you set several dedicated listener ports to the same value, assign them
distinct ports in the same command.

OpenVPN requires `/dev/net/tun`. WireGuard uses the Linux kernel, listens on
all interfaces, and generates one client peer. If a local DNS stub occupies
UDP/53, use `--bind` with the server IPv4 address that receives tunnel traffic
so the DNS router can use port 53 on that interface. OpenVPN and WireGuard enable IPv4 forwarding and install
iptables rules scoped to their tunnel interfaces and address ranges. The
installer uses `10.80.0.0/16` for OpenVPN TCP and `10.81.0.0/16` for OpenVPN
UDP on fresh installs. WireGuard uses `10.79.12.0/24`. Updates preserve saved
pools; older installations can retain `10.79.10.0/24` and `10.79.11.0/24`.

Connection admission follows available server resources and protocol/address-pool
bounds. Clients retain their TCP_NODELAY preferences.

### Existing nginx and Squid installations

Use local shared gateway ports behind nginx while clients keep ports 80/443.
`--shared-bind 127.0.0.1 --port shared-http=18080 --port shared-tls=18443`
moves only the shared gateway. Use `--bind 127.0.0.1` to keep dedicated
backends local too. If `ssh-proxy` is selected, `--port ssh-proxy-alt=0`
leaves port 8080 to Squid. Proxy HTTP/WebSocket traffic to the local HTTP
listener. Raw VPN TLS on shared port 443 requires TCP passthrough; an ordinary
HTTP reverse proxy cannot forward every tunnel. Apache can proxy WS/WSS too.
BHTTP, HCR, and native UDP transports need their own reachable listeners.

### BHTTP, HCR, and app compatibility

BHTTP and HCR ship with checksums and are included by `--tunnels all` and
`ssh-family`.

```sh
sudo ./install.sh --host vpn.example.net --tunnels bhttp,hcr
sudo httptweak-server configure --enable bhttp,hcr
```

BHTTP exports both versions and defaults to v2 with the apps' worker settings.
HCR exports plain and TLS modes and defaults to `hcr_v1`; trust `server.crt`
for TLS. Both carry SSH to a fixed loopback backend and use the shared tunnel
username/password. They use their own binary records, so do not add ordinary
HTTP payloads or route them through a WebSocket-only proxy.

## Manage and repair

Run `sudo httptweak-server` to see service status, change ports or credentials,
add or remove tunnels, export profiles, or control services. Select **7** for maintenance.

![Server management menu for status, configuration, and maintenance](docs/screenshots/management-menu.png)

```sh
sudo httptweak-server status
sudo httptweak-server configure --enable openvpn-wss --port openvpn-wss=9443
sudo httptweak-server configure --username traveler --rotate-password
sudo httptweak-server restart openvpn-wss
sudo httptweak-server verify
sudo httptweak-server repair
sudo httptweak-server reinstall
sudo httptweak-server update /path/to/extracted-new-bundle
```

**Repair** restores missing or damaged binaries from a checksum-verified local
copy. **Reinstall** also rebuilds configs and systemd units from the saved
settings. **Update** uses a newer extracted bundle and runs the installation
with the existing settings, credentials, and keys. Configuration changes can
briefly interrupt current tunnels. An SSH service stop affects every route
served by that SSH process. To close just one SSH listener, remove that route
from the selection with `configure --disable`.

SSH and OpenVPN share a generated account with Hysteria v1,
Hysteria v2, Trojan, Shadowsocks, SOCKS, and HTTP. VLESS/VMess use an independent
generated UUID. WireGuard uses a separate key pair. Re-export after changing a
port or the shared login.

### Online update from Releases

On the VPS, use `curl` to download the latest release and its checksum, verify
them, then update from the extracted directory:

```sh
set -eu
workdir=$(mktemp -d)
cd "$workdir"
release=https://github.com/Wyr-Hub/HTTP-Tweak-Server-Installer/releases/latest/download
curl -fL --retry 3 -O "$release/httptweak-server-linux-amd64.tar.gz"
curl -fL --retry 3 -O "$release/httptweak-server-linux-amd64.tar.gz.sha256"
sha256sum -c httptweak-server-linux-amd64.tar.gz.sha256
tar -xzf httptweak-server-linux-amd64.tar.gz
sudo httptweak-server update "$PWD/httptweak-server-linux-amd64"
```

The same download and verification steps can be used for a fresh installation;
run `sudo ./httptweak-server-linux-amd64/install.sh` as the final step instead.
For an offline update, transfer both release files to the VPS, verify and extract
them, then run `sudo httptweak-server update /path/to/extracted-new-bundle`.
Menu option **7**, then **update**, accepts the same extracted directory.

### Update from Git

Pull the current installer and engines, then apply them to the installed server:

```sh
set -eu
cd /path/to/HTTP-Tweak-Server-Installer
git pull --ff-only
sudo httptweak-server update "$PWD"
```

`git pull` updates the checkout; the management command applies those files to
the running installation. If an older checkout cannot fast-forward, make a fresh
clone and run `update` from that folder; saved server settings and keys are kept.

## Connect the apps

```sh
sudo httptweak-server export /root/http-tweak-client-profiles
```

Transfer the relevant files privately. JSON files named after a tunnel give
the fields to enter in HTTP Tweak. For OpenVPN, import the matching `.ovpn`
profile in the editor and enter its username and password. For OpenVPN WS, use
the exported payload. For alternate listener ports, use the `-alt` profile.
For WSS, also enable TLS and set the exported server
name. For Xray protocols, use the `-xray.json` profile to retain TLS trust
settings, or use the exported URI where appropriate. WireGuard uses
`wireguard.conf`. For SSH, copy the connection settings from the matching export.

## TLS, SNI, and custom payloads

| Setup in HTTP Tweak | Server selection |
| --- | --- |
| SSH with TLS and optional payload | `ssh-tls`. Use Payload for HTTP or WebSocket framing before the SSH stream. |
| OpenVPN with TLS and no payload | `openvpn-tls`. Enable TLS, set SNI, and use the exported OpenVPN TCP profile. |
| OpenVPN with HTTP payload or WebSocket | `openvpn-ws` or `openvpn-wss`. Enable Payload and add TLS for WSS. |
| Xray with an outer HTTP payload | Enable the protocol’s `-payload` route, import its Xray JSON, and enable Payload in its tweak. |
| Xray with an outer HTTPS payload or WSS | Use the `-payload-tls` route, enable Payload + TLS in the tweak, and enter its SNI. |
| Xray with native WS, HTTPUpgrade, gRPC, or XHTTP | Select the underlying VLESS, VMess, or Trojan protocol and set its Xray network. The generated Xray JSON supplies the matching inner path or service name. |

To set an extra SNI hostname, provide `--tls-name edge.example.net` on the
first install. The certificate covers both that name and the server address
given to `--host`. Select TLS 1.2 or TLS 1.3 on clients and use the exported
SNI and certificate. The native Xray server settings remain distinct from the
outer TLS and payload selected in the app tweak.

Each payload route exports WebSocket, GET, HEAD, empty POST, HTTP CONNECT, and
split-write examples. Customize the HTTP path and headers or use the app’s
payload rotation with a complete accepted request in each alternative. A
payload sends one HTTP request before the authenticated tunnel stream. The
relay always connects to the configured tunnel service.

```sh
sudo ./install.sh --host vpn.example.net --tls-name edge.example.net \
  --tunnels ssh-tls,openvpn-tls,openvpn-payload,vless-payload-tls
sudo httptweak-server configure --enable vless --xray-network vless=ws --xray-path vless=/tunnel
sudo httptweak-server configure --enable vmess --xray-network vmess=grpc --xray-path vmess=/rpc
```

OpenVPN UDP, Hysteria, and WireGuard use their native UDP transports. SlowDNS,
Slipstream, MasterDNS, and Soar profiles use the specified carrier and backend
configuration.

### DNS and TLS

SlowDNS, Slipstream, MasterDNS and Soar have separate zones for their selected
backends, including the six Xray protocols. Set shorter base zones if needed, for example
`--zone slipstream=s.example.net`. Slipstream zones may be at most 33
characters including backend prefixes. Each DNS tunnel shares the `dns` port.
Recursive nameserver delegation requires UDP port 53. A custom DNS port
requires clients to contact the DNS endpoint directly on that port.

Use `dns-records.txt` and the JSON settings to configure the DNS records and
client transport. When the server address is an IPv4 literal, provide
`--zone` for each selected DNS carrier.

Server and app settings must agree on the carrier, zone, identity, backend,
and resolver transport. For Soar, use the matching public key and exact exported
destination. UDP-only, TCP-only, and combined modes are selected in the apps.
Keep the same server selected for the server profile and its matching DNS tweak.

The installer creates a certificate for the configured hostname or IP. The
exported Xray TLS profiles carry its trust certificate. Hysteria 2 can use its
exported certificate pin. For TLS modes with manual settings, trust the
exported `server.crt` where supported. Certificate renewal and public CA
integration are manual.

### HCR listener settings

The bundled engine is HCR 0.1.29 – Patch 1. Configure the listener settings:

```sh
sudo httptweak-server configure --enable hcr --hcr-max-download-frame 16384 --hcr-download-poll-timeout-seconds 8 --hcr-diagnostics-interval-seconds 0
```

Frame accepts 1–262140 bytes; diagnostics accept 0 or 10–300 seconds.
A client Frame override must fit the listener limit. Existing installations
receive the defaults when these optional settings are absent.

## Bundle contents and licenses

The Git checkout and release include the installer and management scripts,
all 13 bundled engines, per-engine checksum manifests, component versions in `sources.lock.json`,
licenses in `licenses/`, and applicable source patches in `patches/`. Private
profiles, passwords, and server identities are generated on the VPS.

Third-party software retains its own license. Component source locations and
revisions are recorded in `sources.lock.json`. Xray-core v26.3.27 source is
available from the [upstream source archive](https://codeload.github.com/XTLS/Xray-core/tar.gz/refs/tags/v26.3.27)
under the included Mozilla Public License 2.0. BHTTP/HCR are project-supplied
prebuilt engines; their checksums identify the supplied files.

Release notes describe the changes and validation for each published version.
