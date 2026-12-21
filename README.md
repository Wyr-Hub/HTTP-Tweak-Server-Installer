# HTTP Tweak Server Installer

Install and manage tunnel servers for the HTTP Tweak apps on a Debian or Ubuntu
x86-64 VPS with systemd. Choose one tunnel, a group, or the complete bundle.

## Install

Download both files from the [latest release](https://github.com/Wyr-Hub/HTTP-Tweak-Server-Installer/releases/latest):

- `httptweak-server-linux-amd64.tar.gz`
- `httptweak-server-linux-amd64.tar.gz.sha256`

Transfer them to the VPS, then run:

```sh
set -eu
sha256sum -c httptweak-server-linux-amd64.tar.gz.sha256
tar -xzf httptweak-server-linux-amd64.tar.gz
cd httptweak-server-linux-amd64
sudo ./install.sh
```

The wizard asks for the server hostname or IPv4 address, tunnel selection, and
ports. It installs missing OS packages and generates server credentials and keys.
Open the selected TCP/UDP ports in your VPS provider's firewall. OpenVPN requires
`/dev/net/tun`; WireGuard requires kernel support.

For a scripted installation or a preview:

```sh
./install.sh --list
./install.sh --host vpn.example.net --tunnels all --plan
sudo ./install.sh --host vpn.example.net --tunnels ssh,openvpn-udp,vless
```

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

## Available tunnels

| Family | Selections |
| --- | --- |
| SSH | SSH, WebSocket/HTTP payload, HTTP CONNECT, TLS/WSS |
| BHTTP and HCR | BHTTP v1/v2; HCR plain/TLS over SSH |
| OpenVPN | TCP, UDP, TLS, HTTP/HTTPS payload, WS/WSS |
| Xray | VLESS, VMess, Trojan, Shadowsocks, SOCKS5, HTTP proxy |
| Native UDP | Hysteria 1, Hysteria 2, WireGuard |
| DNS carriers | SlowDNS, Slipstream, MasterDNS, Soar |

The full bundle provides 64 routes. DNS carriers support SSH, OpenVPN TCP,
VLESS, VMess, Trojan, Shadowsocks, SOCKS, and HTTP backends. Use `--list` for
individual route names. Groups include `ssh-family`, `openvpn-family`, `xray`,
`slowdns`, `slipstream`, `masterdns`, and `soar`. `--tunnels all` selects everything.

## Ports and shared listeners

| Listener | Fresh-install default |
| --- | --- |
| SSH | 2222/TCP |
| Shared HTTP / WebSocket | 80/TCP |
| Shared TLS / WSS | 443/TCP |
| SSH HTTP CONNECT | 3128/TCP and 8080/TCP |
| BHTTP | 8081/TCP |
| HCR | 8880/TCP |
| OpenVPN | 1194/TCP and 1194/UDP |
| Hysteria 1 / Hysteria 2 | 36713/UDP / 443/UDP |
| WireGuard | 51820/UDP |
| DNS carriers | 53/UDP and 53/TCP |

Confirm every selected listener with `--plan` or `sudo httptweak-server status`.
Choose custom ports during setup or pass options such as `--port ssh=2223`.
Updates preserve saved ports. Set `--port ssh-proxy-alt=0` to disable the second
HTTP CONNECT listener.

Compatible routes share ports 80/443 by HTTP path or TLS server name. Use the
exported path and SNI in the apps; do not replace them with another route's
values. `--shared-raw` selects one raw TCP route on port 80. Use
`--no-shared-ports` for dedicated listeners.

For an existing reverse proxy, local shared listeners can use
`--shared-bind 127.0.0.1 --port shared-http=18080 --port shared-tls=18443`.
HTTP/WS can be reverse proxied; raw TLS requires TCP passthrough. Native UDP,
BHTTP, and HCR need compatible, reachable listeners.

## DNS carriers and TLS

Use the exported `dns-records.txt` to delegate each DNS carrier's zone. Recursive
DNS requires reachable UDP/53; TCP/53 is also supported. With a custom DNS port,
clients must contact that endpoint directly. If the server address is an IP,
supply a zone for each selected carrier, for example `--zone soar=t.example.net`.

Server and app settings must agree on the carrier, zone, identity, backend,
and resolver transport. For Soar, use the matching public key and exact exported
destination. UDP-only, TCP-only, and combined modes are selected in the apps.
Keep the same server selected for the server profile and its matching DNS tweak.

The installer creates a certificate for the configured hostname or IP. Import
the exported trust certificate or pin where supported. Set `--tls-name` during
setup for an additional certificate name. Public CA integration and certificate
renewal are manual. Use the generated TLS profiles to retain their trust settings.

## Manage, update, and repair

Run `sudo httptweak-server` to open the management menu, or use:

```sh
sudo httptweak-server status
sudo httptweak-server configure --enable openvpn-wss --port openvpn-wss=9443
sudo httptweak-server configure --username traveler --rotate-password
sudo httptweak-server restart openvpn-wss
sudo httptweak-server verify
sudo httptweak-server repair
sudo httptweak-server reinstall
```

Saved settings, credentials, keys, and selected tunnels are preserved during
updates. `repair` restores damaged binaries from the verified local cache;
`reinstall` also recreates service configuration. Changes may briefly interrupt
connections. Stopping the shared SSH process affects its SSH-backed routes.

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
the running installation. If an older checkout cannot fast-forward after the
repository history cleanup, make a fresh clone and run `update` from that folder.

Admission follows available server resources and protocol/address-pool bounds.
Clients retain their TCP_NODELAY preferences. The Linux DNS router handles
backend socket allocation and parallel public UDP reception automatically.

## Connect the apps

```sh
sudo httptweak-server export /root/http-tweak-client-profiles
```

Transfer profiles privately. Import the matching OpenVPN, Xray, or WireGuard
profile, or enter the exported SSH/DNS connection settings in the apps. Use the
exported payload for HTTP/WS routes and the exported SNI for TLS/WSS. Re-export
after changing a port or shared login.

SSH, OpenVPN, Hysteria, and password-based Xray routes use the generated shared
account. VLESS/VMess use a separate UUID; WireGuard uses its own keys.

## Bundle contents and licenses

Both the Git checkout and release include the installer and management scripts, all 13 bundled
engines, per-engine checksum manifests, component versions in `sources.lock.json`,
licenses in `licenses/`, and applicable source patches in `patches/`. Private
profiles, passwords, and server identities are generated on the VPS.

Third-party software retains its own license. Component source locations and
revisions are recorded in `sources.lock.json`. Xray-core v26.3.27 source is
available from the [upstream source archive](https://codeload.github.com/XTLS/Xray-core/tar.gz/refs/tags/v26.3.27)
under the included Mozilla Public License 2.0. BHTTP/HCR are project-supplied
prebuilt engines; their checksums identify the supplied files.

Release notes describe the changes and validation for each published version.
