"""Generate systemd services and matching private client profiles."""
import base64
import dns_buffers
import hcr_settings
from dataclasses import dataclass
import hashlib
import ipaddress
import json
from pathlib import Path
import secrets
import soar
import ssl
import uuid

from catalog import (CARRIERS, DNS_BACKENDS, DNS_EGRESS_PORT, INTERNAL_PORTS, LOOPBACK, OPENVPN_DIRECT, SHARED_HTTP_PORT, SHARED_OPENVPN_WS_PORT,
                     SHARED_ROUTE_PORTS, SHARED_SSH_PORT, SHARED_TLS, SHARED_TLS_PORT, SHARED_WS, SHARED_XRAY_PORTS,
                     SSH_FIELDS, STREAM_SSH, TUNNELS, XRAY, XRAY_NATIVE, XRAY_WRAPPERS, alternate_port, binding, layout, port_key,
                     shared_binding, shared_domain, shared_http, shared_listener_port, shared_raw, shared_selection,
                     shared_tls, zones)

ROOT = Path("/opt/httptweak-public")
CONFIG = Path("/etc/httptweak-public")
CURRENT = CONFIG / "current"
STATE = Path("/var/lib/httptweak-public")
IDENTITY = STATE / "identity"
GROUP = "httptweak-tunnel"
# The prebuilt HCR engine treats zero as its small default, not as unlimited.
# Use its integer ceiling so CPU, memory, and kernel resources are reached first.
HCR_RESOURCE_LIMIT = (1 << 63) - 1
OPENVPN_PEER_ID_MAX = (1 << 24) - 2
UNIT_PREFIX = "httptweak-tunnel-"
UNIT_DIR = Path("/etc/systemd/system")
NETWORKS = {"openvpn-tcp": ("htovtcp", "10.79.10.0/24"),
            "openvpn-udp": ("htovudp", "10.79.11.0/24"),
            "openvpn-tcp-alt": ("htovtcpalt", "10.79.13.0/24"),
            "openvpn-udp-alt": ("htovudpalt", "10.79.14.0/24"),
            "wireguard": ("htwireguard", "10.79.12.0/24")}
CERT, KEY = IDENTITY / "server.crt", IDENTITY / "server.key"

def service_networks(settings):
    """Resolve private OpenVPN pools and reject overlaps with sibling services."""
    overrides = settings.get("openvpn_subnets", {})
    if not isinstance(overrides, dict) or overrides.keys() - (NETWORKS.keys() - {"wireguard"}):
        raise ValueError("OpenVPN subnet names must be openvpn-tcp, openvpn-udp, openvpn-tcp-alt, or openvpn-udp-alt.")
    networks = dict(NETWORKS)
    private = [ipaddress.ip_network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
    for name, subnet in overrides.items():
        network = ipaddress.ip_network(subnet, strict=True)
        if network.version != 4 or not 16 <= network.prefixlen <= 24 or not any(network.subnet_of(block) for block in private):
            raise ValueError("OpenVPN pools must be private IPv4 networks with prefix /16 through /24.")
        networks[name] = (NETWORKS[name][0], str(network))
    seen = []
    for name, (_, subnet) in networks.items():
        network = ipaddress.ip_network(subnet)
        for previous, other in seen:
            if network.overlaps(other):
                raise ValueError(f"OpenVPN/WireGuard subnets overlap: {name} and {previous}.")
        seen.append((name, network))
    return networks

def encoded(value):
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"

def generate(command, run, target):
    if not target.exists():
        run(command, capture_output=True)

def shared_certificate(settings):
    domain = shared_domain(settings)
    label = hashlib.sha256(domain.encode()).hexdigest()[:16]
    return IDENTITY / f"shared-{label}.crt", IDENTITY / f"shared-{label}.key"

def create_identity(settings, services, credentials, run, private):
    host = settings["host"]
    tls_name = settings.get("tls_name") or host
    tls_identity = IDENTITY / "tls-host"
    if tls_identity.exists() and tls_identity.read_text().strip() != tls_name:
        raise ValueError("The installed TLS name is tied to its certificate. Choose --tls-name on the initial installation.")
    san = "DNS:" + host
    try:
        ipaddress.IPv4Address(host)
        san = "IP:" + host
    except ipaddress.AddressValueError:
        pass
    if tls_name != host:
        san += ",DNS:" + tls_name
    if not CERT.exists():
        run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes",
             "-days", "825", "-subj", f"/CN={host}", "-addext", f"subjectAltName={san}",
             "-keyout", KEY, "-out", CERT], capture_output=True)
        private(tls_identity, tls_name + "\n")
    if shared_tls(settings):
        cert, key = shared_certificate(settings)
        domain = shared_domain(settings)
        if not (cert.exists() and key.exists()):
            run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes",
                 "-days", "825", "-subj", "/CN=HTTP Tweak Shared TLS", "-addext",
                 f"subjectAltName=DNS:{domain},DNS:*.{domain}", "-keyout", key, "-out", cert], capture_output=True)
    if "ssh" in services:
        path = IDENTITY / "ssh-host"
        generate(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", path], run, path)
    if {"openvpn-tcp", "openvpn-udp"} & services:
        ca, ca_key = IDENTITY / "ovpn-ca.crt", IDENTITY / "ovpn-ca.key"
        generate(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes",
                  "-days", "3650", "-subj", "/CN=HTTP Tweak OpenVPN CA", "-keyout", ca_key, "-out", ca], run, ca)
        vpn_key, leaf, csr = (IDENTITY / name for name in ("ovpn.key", "ovpn.crt", "ovpn.csr"))
        ext = IDENTITY / "ovpn.ext"
        if not leaf.exists():
            run(["openssl", "req", "-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes",
                 "-subj", f"/CN={host}", "-keyout", vpn_key, "-out", csr], capture_output=True)
            private(ext, f"keyUsage=critical,digitalSignature,keyAgreement\n"
                         f"extendedKeyUsage=serverAuth\nsubjectAltName={san}\n")
            run(["openssl", "x509", "-req", "-in", csr, "-CA", ca, "-CAkey", ca_key,
                 "-CAcreateserial", "-days", "825", "-extfile", ext, "-out", leaf], capture_output=True)
            csr.unlink()
            ext.unlink()
    if any(f"slowdns-{backend}" in services for backend in DNS_BACKENDS):
        path = IDENTITY / "slowdns.key"
        generate([ROOT / "bin/dnstt-server", "-gen-key", "-privkey-file", path,
                  "-pubkey-file", IDENTITY / "slowdns.pub"], run, path)
    if any(service.startswith("soar-") for service in services):
        soar.ensure_key(IDENTITY)
    if any(service.startswith("masterdns-") for service in services):
        path = IDENTITY / "masterdns.key"
        if not path.exists():
            private(path, secrets.token_hex(16) + "\n")
    if "wireguard" in services and "wg_server" not in credentials:
        for peer in ("server", "client"):
            key = run(["wg", "genkey"], capture_output=True).stdout.strip()
            credentials[f"wg_{peer}"] = key
            credentials[f"wg_{peer}_public"] = run(["wg", "pubkey"], input=key + "\n", capture_output=True).stdout.strip()

def quote_arg(value):
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$") + '"'

@dataclass
class Service:
    command: tuple
    needs: tuple = ()
    privileged: bool = False
    stop: tuple = ()
    after: tuple = ()

    def unit(self, name):
        if name == "dns-buffers": return dns_buffers.unit(ROOT, "public")
        dep = " ".join(unit_name(key) for key in self.needs)
        order = " ".join(unit_name(key) for key in self.needs + self.after)
        lines = ["[Unit]", f"Description=HTTP Tweak {name}", "Wants=network-online.target",
                 "After=network-online.target " + order]
        if dep:
            lines += ["Requires=" + dep, "PartOf=" + dep]
        lines += ["", "[Service]", "Type=oneshot" if self.stop else "Type=simple",
                  "ExecStart=" + " ".join(map(quote_arg, self.command))]
        if self.stop:
            lines += ["RemainAfterExit=yes", "ExecStop=" + " ".join(map(quote_arg, self.stop))]
        else:
            lines += ["Restart=on-failure", "RestartSec=2s"]
        lines += ["UMask=0077", "LimitNOFILE=infinity", "TasksMax=infinity", "PrivateTmp=true", "ProtectHome=true", "NoNewPrivileges=true"]
        if not self.privileged:
            capability = "" if name == "dns-egress" else "CAP_NET_BIND_SERVICE"
            lines += [f"User={GROUP}", f"Group={GROUP}", "ProtectSystem=strict",
                      "AmbientCapabilities=" + capability, "CapabilityBoundingSet=" + capability]
        lines += ["", "[Install]", "WantedBy=multi-user.target", ""]
        return "\n".join(lines)

def unit_name(name):
    return f"{UNIT_PREFIX}{name}.service"

def for_service(settings, service):
    for name, _, host, port in layout(settings):
        if service == name:
            return host, port
    raise RuntimeError(f"Missing listener for {service}")

def openvpn_config(service, host, port, settings):
    interface, subnet = service_networks(settings)[service]
    network = ipaddress.ip_network(subnet)
    proto = "udp" if service.startswith("openvpn-udp") else "tcp-server"
    # OpenVPN has no unlimited sentinel and allocates tables from max-clients.
    # Follow the host's file-descriptor ceiling instead of a fixed user quota.
    descriptor_ceiling = Path('/proc/sys/fs/nr_open')
    max_clients = min(OPENVPN_PEER_ID_MAX, int(descriptor_ceiling.read_text())
                      if descriptor_ceiling.is_file() else OPENVPN_PEER_ID_MAX)
    return f"""local {host}
port {port}
proto {proto}
dev {interface}
dev-type tun
topology subnet
server {network.network_address} {network.netmask}
max-clients {max_clients}
ca {IDENTITY}/ovpn-ca.crt
cert {IDENTITY}/ovpn.crt
key {IDENTITY}/ovpn.key
dh none
tls-version-min 1.2
data-ciphers AES-256-GCM:AES-128-GCM
verify-client-cert none
username-as-common-name
duplicate-cn
script-security 2
auth-user-pass-verify "{ROOT}/bin/ssh-server verify-password -config {CURRENT}/ssh.json" via-file
tmp-dir {STATE}
push "redirect-gateway def1"
push "dhcp-option DNS 1.1.1.1"
keepalive 15 90
persist-key
persist-tun
verb 3
"""

def openvpn_profile(host, port, proto, ca):
    return f"""client
dev tun
proto {proto}
remote {host} {port}
nobind
persist-key
persist-tun
remote-cert-tls server
verify-x509-name {host} name
auth-user-pass
auth-nocache
verb 3
<ca>
{ca.strip()}
</ca>
"""

def xray_config(name, host, port, credentials, username, settings):
    password = credentials["password"]
    token = credentials["uuid"]
    options = {
        "vless": {"clients": [{"id": token}], "decryption": "none"},
        "vmess": {"clients": [{"id": token, "alterId": 0}]},
        "trojan": {"clients": [{"password": password}]},
        "shadowsocks": {"method": "aes-256-gcm", "password": password, "network": "tcp,udp"},
        "socks": {"auth": "password", "accounts": [{"user": username, "pass": password}], "udp": False},
        "http": {"accounts": [{"user": username, "pass": password}]},
    }
    inbound = {"listen": host, "port": port, "protocol": XRAY[name], "settings": options[name]}
    stream = xray_stream(name, settings)
    if stream.get("security") == "tls":
        stream["tlsSettings"]["certificates"] = [{"certificateFile": str(CERT), "keyFile": str(KEY)}]
    inbound["streamSettings"] = stream
    inbounds = [inbound]
    if name in XRAY_NATIVE and name in shared_selection(settings):
        raw, ws = SHARED_XRAY_PORTS[name]
        for endpoint, network in ((raw, "tcp"), (ws, "ws")):
            inbounds.append(dict(inbound, listen=LOOPBACK, port=endpoint,
                                 streamSettings=shared_xray_stream(name, network)))
    value = {"log": {"loglevel": "warning"}, "inbounds": inbounds, "outbounds": [{"protocol": "freedom"}]}
    if any(f"{carrier}-{name}" in settings["tunnels"] for carrier in CARRIERS):
        # Carrier backends originate on this host. Keep their existing ports
        # and advertised Soar targets, including during updates of old installs.
        sources = [LOOPBACK, "::1"]
        if settings["bind"] != "0.0.0.0": sources.append(settings["bind"])
        # Apply freedom's destination rules before dialing the private relay.
        value["outbounds"].append({"tag": "dns-egress", "protocol": "freedom",
                                  "streamSettings": {"sockopt": {"dialerProxy": "dns-egress-proxy"}}})
        value["outbounds"].append({"tag": "dns-egress-proxy", "protocol": "http", "settings": {
            "servers": [{"address": LOOPBACK, "port": DNS_EGRESS_PORT}]}})
        value["routing"] = {"rules": [{"type": "field", "network": "tcp", "source": sources,
                                       "outboundTag": "dns-egress"}]}
    return value

def shared_xray_stream(route, network):
    stream = {"network": network}
    if network == "ws":
        stream["wsSettings"] = {"path": f"/{route}"}
    return stream

def shared_gateway_config(settings, endpoint):
    selected = shared_selection(settings)
    ssh = f"{LOOPBACK}:{SHARED_SSH_PORT}"
    openvpn_ws = f"{LOOPBACK}:{SHARED_OPENVPN_WS_PORT}"
    raw = shared_raw(settings)
    backends = {"ssh": ssh}
    if "openvpn-tcp" == raw or "openvpn-tls" in selected:
        backends["openvpn-tcp"] = endpoint("openvpn-tcp")
    paths = {}
    names = {}
    config = {"paths": paths, "names": names}
    if shared_http(settings):
        config["http"] = shared_binding(settings)
    if shared_tls(settings):
        domain = shared_domain(settings)
        cert, key = shared_certificate(settings)
        config.update(https=shared_binding(settings, secure=True), cert=str(cert), key=str(key))
        tls_targets = {"ssh-tls": ssh, "openvpn-wss": openvpn_ws, "openvpn-tls": backends.get("openvpn-tcp")}
        for route, name in SHARED_TLS.items():
            if route in selected:
                names[f"{name}.{domain}"] = tls_targets[route]
    for route, path in SHARED_WS.items():
        if route in selected:
            paths[path] = ssh if route == "ssh-ws" else openvpn_ws
    for route in XRAY_NATIVE:
        if route in selected:
            raw_port, ws_port = SHARED_XRAY_PORTS[route]
            backends[route] = f"{LOOPBACK}:{raw_port}"
            paths[f"/{route}"] = f"{LOOPBACK}:{ws_port}"
            names[f"{route}-tls.{domain}"] = backends[route]
            names[f"{route}-wss.{domain}"] = paths[f"/{route}"]
    if raw:
        config["raw"] = backends[raw]
    return config

def render(settings, credentials, password_hash):
    hcr = hcr_settings.validate(settings.get("hcr"))
    files, services, profiles = {}, {}, {}
    chosen = set(settings["tunnels"])
    shared = shared_selection(settings)
    listeners = {row[0] for row in layout(settings)}
    cert = CERT.read_text()
    tls_name = settings.get("tls_name") or settings["host"]
    username, password, host = settings["username"], credentials["password"], settings["host"]
    cert_paths = {"cert": str(CERT), "key": str(KEY)}
    def config(name, value):
        filename = name + ".json"
        files[filename] = encoded(value)
        return CURRENT / filename
    def binary(name):
        return ROOT / "bin" / name
    def local(key):
        return f"{LOOPBACK}:{INTERNAL_PORTS[key]}"
    def endpoint(service):
        address, port = for_service(settings, service)
        return f"{LOOPBACK if address == '0.0.0.0' else address}:{port}"
    def service(name, executable, *args, needs=(), privileged=False, stop=(), after=()):
        services[name] = Service((executable, *args), needs, privileged, stop, after)

    if {"ssh", "openvpn-tcp", "openvpn-udp"} & listeners:
        ssh = {"listen_address": settings["bind"], "host_key_file": str(IDENTITY / "ssh-host"),
               "tls_cert_file": str(CERT), "tls_key_file": str(KEY), "tls_min_version": "1.2",
               "udpgw_address": f"{LOOPBACK}:{settings['ports']['udpgw']}",
               "users": {username: {"password_hash": password_hash}}, "max_connections": 0,
               "ssh_backend_port": INTERNAL_PORTS["ssh-backend"] if chosen.intersection(
                   {*STREAM_SSH, *(f"{c}-ssh" for c in CARRIERS)}) else 0}
        dns_ssh = any(f"{c}-ssh" in chosen for c in CARRIERS)
        if dns_ssh:
            ssh["dns_egress_address"] = f"{LOOPBACK}:{DNS_EGRESS_PORT}"
            # Retain the installed/exported target so updates keep working with
            # imported Soar profiles. Only the private listener's internal tag changes.
            ssh["ssh_backend_port"] = 0
            ssh["ssh_backend_listeners"] = {"dns_ssh": INTERNAL_PORTS["ssh-backend"]}
        ssh.update({field: settings["ports"][route] if route in chosen and not shared_listener_port(settings, route) else 0
                    for route, field in SSH_FIELDS.items()})
        if "ssh-proxy" in chosen and (port := alternate_port(settings, "ssh-proxy")):
            ssh["http_proxy_alternate_port"] = port
        if shared.intersection(("ssh-ws", "ssh-tls")) or shared_raw(settings) == "ssh":
            ssh["local_gateway_port"] = SHARED_SSH_PORT
        path = config("ssh", ssh)
        if "ssh" in listeners:
            service("ssh", binary("ssh-server"), "serve", "-config", path, needs=("dns-egress",) if dns_ssh else ())
    for name in (*OPENVPN_DIRECT, *(f"{name}-alt" for name in OPENVPN_DIRECT)):
        if name not in listeners:
            continue
        address, port = for_service(settings, name)
        files[name + ".conf"] = openvpn_config(name, address, port, settings)
        service(name, "/usr/sbin/openvpn", "--config", CURRENT / (name + ".conf"),
                needs=(name + "-network",), privileged=True)
    for name in ("openvpn-ws", "openvpn-wss", "openvpn-tls"):
        if name in chosen and not shared_listener_port(settings, name):
            plain = binding(settings, name) if name == "openvpn-ws" else ""
            secure = binding(settings, name) if name == "openvpn-wss" else ""
            raw = binding(settings, name) if name == "openvpn-tls" else ""
            service(name, binary("openvpn-ws"), "-listen", plain, "-tls-listen", secure, "-raw-tls-listen", raw,
                    "-target", endpoint("openvpn-tcp"), "-cert", CERT, "-key", KEY, needs=("openvpn-tcp",))
    if "shared-openvpn-ws" in listeners:
        service("shared-openvpn-ws", binary("openvpn-ws"), "-listen", f"{LOOPBACK}:{SHARED_OPENVPN_WS_PORT}",
                "-tls-listen", "", "-target", endpoint("openvpn-tcp"), needs=("openvpn-tcp",))
    if "shared-gateway" in listeners:
        gateway = shared_gateway_config(settings, endpoint)
        after = tuple(sorted(listeners.intersection(("ssh", "openvpn-tcp", "shared-openvpn-ws", *XRAY_NATIVE))))
        service("shared-gateway", binary("openvpn-ws"), "shared", "-config", config("shared-gateway", gateway), after=after)

    if "bhttp" in chosen:
        service("bhttp", binary("bhttp-server"), "-listen", binding(settings, "bhttp"),
                "-target", local("ssh-backend"), "-session-timeout", "120s", "-bhttp-v2-max-lanes", "192", needs=("ssh",))
    if "hcr" in chosen:
        service("hcr", binary("hcr-server"), "--listen", binding(settings, "hcr"),
                "--target", local("ssh-backend"), "--transport", "auto", "--tls-cert", CERT, "--tls-key", KEY,
                "--max-download-frame", hcr["max_download_frame"],
                "--download-poll-timeout", str(hcr["download_poll_timeout_seconds"]) + "s",
                "--diagnostics-interval", str(hcr["diagnostics_interval_seconds"]) + "s",
                "--max-connections", HCR_RESOURCE_LIMIT, "--max-sessions", HCR_RESOURCE_LIMIT,
                "--max-sessions-per-ip", HCR_RESOURCE_LIMIT, needs=("ssh",))
    if "dns-egress" in listeners:
        service("dns-egress", binary("dns-egress"), "-listen", f"{LOOPBACK}:{DNS_EGRESS_PORT}")
    for name in XRAY:
        if name in listeners:
            address, port = for_service(settings, name)
            path = config(name, xray_config(name, address, port, credentials, username, settings))
            carried = any(f"{carrier}-{name}" in chosen for carrier in CARRIERS)
            service(name, binary("xray"), "run", "-config", path, needs=("dns-egress",) if carried else ())
    for route, (backend, secure) in XRAY_WRAPPERS.items():
        if route in chosen:
            address = binding(settings, route)
            service(route, binary("openvpn-ws"), "-listen", "" if secure else address,
                    "-tls-listen", address if secure else "", "-target", endpoint(backend),
                    "-cert", CERT, "-key", KEY, needs=(backend,))
    if "hy1" in chosen:
        path = config("hy1", dict(cert_paths, listen=binding(settings, "hy1"), protocol="udp", obfs=password,
                                 max_conn_client=1 << 60,
                                 auth={"mode": "password", "config": {"password": username}}))
        service("hy1", binary("hysteria-server"), "-config", path, "server")
    if "hy2" in chosen:
        path = config("hy2", {"listen": binding(settings, "hy2"), "tls": cert_paths,
                             "auth": {"type": "password", "password": password},
                             "quic": {"maxIncomingStreams": 1 << 60}})
        service("hy2", binary("hysteria2-server"), "server", "-c", path)
    dns_zones = zones(settings)
    routes = []
    for name, zone in dns_zones.items():
        carrier, backend = name.split("-")
        back_service = "openvpn-tcp" if backend == "openvpn" else backend
        target = local("ssh-backend") if backend == "ssh" else endpoint(back_service)
        if carrier == "slowdns":
            service(name, binary("dnstt-server"), "-diagnostics", "-mtu", 1232, "-udp", local(name), "-privkey-file", IDENTITY / "slowdns.key",
                    zone, target, needs=(back_service,))
        elif carrier == "slipstream":
            service(name, binary("slipstream-server"), "--dns-listen-host", LOOPBACK, "--dns-listen-port",
                    INTERNAL_PORTS[name], "--domain", zone, "--target-address", target, "--cert", CERT,
                    "--key", KEY, "--max-connections", "0", needs=(back_service,))
        elif carrier == "soar":
            path = config(name, {"listen": local(name), "zone": zone,
                                 "key_file": str(IDENTITY / "soar.key"), "target": target})
            service(name, binary("soar-server"), "-config", path, needs=(back_service,))
        else:
            target_ip, target_port = target.split(":")
            path = config(name, {"PROTOCOL_TYPE": "TCP", "UDP_HOST": LOOPBACK, "UDP_PORT": INTERNAL_PORTS[name],
                                 "DOMAIN": [zone], "FORWARD_IP": target_ip, "FORWARD_PORT": int(target_port),
                                 "DATA_ENCRYPTION_METHOD": 5, "ENCRYPTION_KEY_FILE": str(IDENTITY / "masterdns.key"),
                                 "MAX_ALLOWED_CLIENT_ACTIVE_STREAMS_PER_SESSION": 65535,
                                 "LOG_LEVEL": "WARN"})
            service(name, binary("masterdns-server"), "-nowait", "-json", path, needs=(back_service,))
        routes.extend(("-route", f"{zone}={local(name)}"))
    if "dns" in listeners:
        service("dns-buffers", "/usr/bin/python3", ROOT / "dns_buffers.py", "--ensure", "--owner", "public",
                stop=("/usr/bin/python3", ROOT / "dns_buffers.py", "--restore", "--owner", "public"), privileged=True)
        service("dns", binary("dns-router"), "-listen", f"{settings['bind']}:{settings['ports']['dns']}",
                *routes, needs=("dns-buffers",), after=tuple(dns_zones))

    if "wireguard" in chosen:
        files["htwireguard.conf"] = f"""[Interface]
Address = 10.79.12.1/24
ListenPort = {settings['ports']['wireguard']}
PrivateKey = {credentials['wg_server']}

[Peer]
PublicKey = {credentials['wg_client_public']}
AllowedIPs = 10.79.12.2/32
"""
        target = CURRENT / "htwireguard.conf"
        service("wireguard", "/usr/bin/wg-quick", "up", target, needs=("wireguard-network",),
                stop=("/usr/bin/wg-quick", "down", target), privileged=True)
        profiles["wireguard.conf"] = f"""[Interface]
PrivateKey = {credentials['wg_client']}
Address = 10.79.12.2/32
DNS = 1.1.1.1
MTU = 1280

[Peer]
PublicKey = {credentials['wg_server_public']}
Endpoint = {host}:{settings['ports']['wireguard']}
AllowedIPs = 0.0.0.0/0
PersistentKeepalive = 25
"""
    for name, (interface, subnet) in service_networks(settings).items():
        if name in listeners:
            service(name + "-network", ROOT / "network.sh", "up", interface, subnet,
                    stop=(ROOT / "network.sh", "down", interface, subnet), privileged=True)
    ca_path = IDENTITY / "ovpn-ca.crt"
    for route in settings["tunnels"]:
        port = settings["ports"][port_key(route)]
        route_settings = {"tunnel": TUNNELS[route].name, "host": host, "port": port}
        backend = route.rsplit("-", 1)[-1] if route in dns_zones else XRAY_WRAPPERS.get(route, (route, False))[0]
        if route in dns_zones:
            route_settings["zone"] = dns_zones[route]
        if route.startswith("openvpn-") or backend == "openvpn":
            proto = "udp" if route == "openvpn-udp" else "tcp-client"
            remote_port = settings["ports"]["openvpn-tcp"] if backend == "openvpn" else port
            profiles[route + ".ovpn"] = openvpn_profile(host, remote_port, proto, ca_path.read_text())
            route_settings.update(username=username, password=password, profile=route + ".ovpn")
        if route in (*SSH_FIELDS, *STREAM_SSH) or backend == "ssh":
            route_settings.update(username=username, password=password, udpgw=f"{LOOPBACK}:{settings['ports']['udpgw']}")
        if route == "bhttp":
            route_settings.update(versions=[1, 2], protocol="bhttp", bhttp_version=2, bhttp_chunk_size=1399,
                                  bhttp_download_batch=8, bhttp_upload_workers=2, bhttp_download_workers=4)
        if route == "hcr":
            route_settings.update(modes=["hcr_v1", "hcr_v1_plain"], protocol="hcr", hcr_transport="hcr_v1",
                                  hcr_download_batch=8, hcr_upload_workers=16, hcr_download_workers=32,
                                  hcr_chunk_size=0, hcr_frame_size=0, hcr_auto_calibration=False, hcr_adaptive_download=False,
                                  sni=tls_name, certificate="server.crt")
        if route in ("ssh", "ssh-ws", "ssh-tls", "openvpn-ws", "openvpn-wss") or route in XRAY_WRAPPERS:
            payloads = payload_examples("/openvpn" if route.startswith("openvpn") else "/")
            route_settings.update(payload=payloads["websocket"], payload_examples=payloads)
        if route == "openvpn-tls":
            route_settings["method"] = "TLS"
        if route in XRAY_WRAPPERS:
            route_settings["method"] = "Payload + TLS" if XRAY_WRAPPERS[route][1] else "Payload"
            route_settings["proxy"] = f"{host}:{port}"
        if route == "ssh-proxy":
            route_settings["method"] = "Proxy"
            route_settings["proxy_host"] = host
            route_settings["proxy_port"] = port
            route_settings["server_port"] = settings["ports"]["ssh"] if "ssh" in chosen else port
        if route in ("ssh-tls", "openvpn-wss", "openvpn-tls") or XRAY_WRAPPERS.get(route, (None, False))[1]:
            route_settings.update(sni=tls_name, certificate="server.crt")
        if route in ("hy1", "hy2"):
            route_settings.update(sni=host, certificate="server.crt")
        if route == "hy1":
            route_settings.update(auth_str=username, obfs=password)
        if backend in ("socks", "http"):
            route_settings.update(username=username, password=password)
        if backend in ("hy2", "trojan", "shadowsocks"):
            route_settings["password"] = password
        if backend in ("vless", "vmess"):
            route_settings["uuid"] = credentials["uuid"]
        if backend == "shadowsocks":
            route_settings["cipher"] = "aes-256-gcm"
            route_settings.setdefault("method", route_settings["cipher"])
        if route.startswith("slowdns-"):
            route_settings["public_key"] = (IDENTITY / "slowdns.pub").read_text().strip()
            route_settings.update(sessions=1, kcp_window=512, multi_login=False,
                                  auto_calibration=False, qname_limit=0, edns_limit=0)
        if route.startswith("slipstream-"):
            route_settings["certificate"] = "server.crt"
        if route.startswith("soar-"):
            back_service = "openvpn-tcp" if backend == "openvpn" else backend
            destination = local("ssh-backend") if backend == "ssh" else endpoint(back_service)
            route_settings.update(public_key=(IDENTITY / "soar.pub").read_text().strip(), target=destination,
                                  resolvers=["[local]"], tcp="auto", discovery=False)
        if route.startswith("masterdns-"):
            route_settings.update(encryption_method=5, encryption_key=(IDENTITY / "masterdns.key").read_text().strip())
        if route == "wireguard":
            route_settings["profile"] = "wireguard.conf"
        if backend in XRAY:
            stream = xray_stream(backend, settings)
            route_settings["network"] = stream["network"]
            if stream.get("security") == "tls":
                route_settings.update(xray_sni=tls_name, certificate="server.crt")
                route_settings.setdefault("sni", tls_name)
            profiles[route + "-xray.json"] = encoded(xray_client(backend, route_settings, cert, stream))
        profiles[route + ".json"] = encoded(route_settings)
        if port := alternate_port(settings, route):
            alternate = f"{route}-alt"
            alternate_settings = dict(route_settings, port=port)
            if route in OPENVPN_DIRECT:
                alternate_settings["profile"] = alternate + ".ovpn"
                profiles[alternate + ".ovpn"] = openvpn_profile(host, port, proto, ca_path.read_text())
            elif route == "ssh-proxy":
                alternate_settings.update(proxy_port=port, server_port=settings["ports"]["ssh"] if "ssh" in chosen else port)
            profiles[alternate + ".json"] = encoded(alternate_settings)
        if route_settings.get("network", "tcp") == "tcp":
            make_uri(route, route_settings, cert, profiles)
    if "shared-gateway" in listeners:
        render_shared_profiles(settings, profiles)
    profiles["server.crt"] = cert
    if dns_zones:
        profiles["dns-records.txt"] = ("Create an A record for your nameserver hostname pointing to this VPS.\n"
                                       "Delegate each selected zone by adding an NS record to that hostname.\n"
                                       + "\n".join(f"{zone}. NS ns.YOUR-DOMAIN." for zone in dns_zones.values()) + "\n")
    return files, services, profiles

def render_shared_profiles(settings, profiles):
    selected = shared_selection(settings)
    domain = shared_domain(settings) if shared_tls(settings) else None
    if domain:
        cert, _ = shared_certificate(settings)
        certificate = cert.read_text()
        profiles["shared-tls.crt"] = certificate
    raw = shared_raw(settings)
    for route in (*SHARED_WS, *SHARED_TLS, "ssh", "openvpn-tcp"):
        if route not in selected or (route in ("ssh", "openvpn-tcp") and route != raw):
            continue
        secure = route in SHARED_TLS
        port = SHARED_TLS_PORT if secure else SHARED_HTTP_PORT
        name = "shared-" + route
        row = json.loads(profiles[route + ".json"])
        row["port"] = port
        path = SHARED_WS.get(route) or ("/openvpn" if route == "openvpn-wss" else "/ssh" if route == "ssh-tls" else None)
        if path:
            payloads = payload_examples(path)
            payloads.pop("connect", None)
            row.update(path=path, payload=payloads["websocket"], payload_examples=payloads)
            row["method"] = "Payload + TLS" if secure and route != "ssh-tls" else "Payload"
        else:
            row.pop("payload", None)
            row.pop("payload_examples", None)
        if secure:
            row.update(sni=f"{SHARED_TLS[route]}.{domain}", certificate="shared-tls.crt")
            if route in ("ssh-tls", "openvpn-tls"):
                row["method"] = "TLS"
        if route.startswith("openvpn-"):
            row["profile"] = name + ".ovpn"
            ca = (IDENTITY / "ovpn-ca.crt").read_text()
            profiles[name + ".ovpn"] = openvpn_profile(row["host"], port, "tcp-client", ca)
        profiles[name + ".json"] = encoded(row)
        if shared_listener_port(settings, route):
            profiles[route + ".json"] = profiles[name + ".json"]
            if route.startswith("openvpn-"):
                profiles[route + ".ovpn"] = profiles[name + ".ovpn"]
    for route in XRAY_NATIVE:
        if route not in selected:
            continue
        primary = json.loads(profiles[route + ".json"])
        modes = [("ws", "ws", False), ("wss", "ws", True), ("tls", "tcp", True)]
        if raw == route:
            modes.append(("tcp", "tcp", False))
        for label, network, secure in modes:
            name = f"shared-{route}-{label}"
            row = {key: primary[key] for key in ("tunnel", "host", "uuid", "password") if key in primary}
            row.update(port=SHARED_TLS_PORT if secure else SHARED_HTTP_PORT, network=network)
            stream = shared_xray_stream(route, network)
            if network == "ws":
                row["path"] = stream["wsSettings"]["path"]
            if secure:
                server_name = f"{route}-{label}.{domain}"
                row.update(sni=server_name, xray_sni=server_name, certificate="shared-tls.crt")
                stream.update(security="tls", tlsSettings={"minVersion": "1.2"})
            profiles[name + ".json"] = encoded(row)
            profiles[name + "-xray.json"] = encoded(xray_client(route, row, certificate, stream))

def make_uri(route, row, cert, profiles):
    from urllib.parse import quote, urlencode
    endpoint = f"{row['host']}:{row['port']}"
    uri = None
    if route == "vless":
        query = urlencode({"type": "tcp", "encryption": "none", "security": "tls", "sni": row["sni"]})
        uri = f"vless://{row['uuid']}@{endpoint}?{query}#HTTP-Tweak"
    elif route == "vmess":
        body = {"v": "2", "ps": "HTTP Tweak VMess", "add": row["host"], "port": str(row["port"]),
                "id": row["uuid"], "aid": "0", "scy": "auto", "net": "tcp", "type": "none", "tls": ""}
        uri = "vmess://" + base64.b64encode(json.dumps(body).encode()).decode()
    elif route == "shadowsocks":
        token = base64.urlsafe_b64encode(f"{row['cipher']}:{row['password']}".encode()).decode().rstrip("=")
        uri = f"ss://{token}@{endpoint}#HTTP-Tweak"
    elif route in ("trojan", "hy2"):
        token = quote(row["password"], safe="")
        sni = urlencode({"sni": row["sni"]})
        if route == "hy2":
            pin = hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert)).hexdigest()
            uri = f"hysteria2://{token}@{endpoint}/?{sni}&pinSHA256={pin}#HTTP-Tweak"
        else:
            uri = f"trojan://{token}@{endpoint}?{sni}&security=tls&type=tcp#HTTP-Tweak"
    if uri:
        profiles[route + ".uri"] = uri + "\n"

def default_settings(host, bind, tunnels, ports):
    return {"host": host, "bind": bind, "tunnels": tunnels, "ports": ports, "zones": {},
            "openvpn_subnets": {"openvpn-tcp": "10.80.0.0/16", "openvpn-udp": "10.81.0.0/16",
                                "openvpn-tcp-alt": "10.82.0.0/16", "openvpn-udp-alt": "10.83.0.0/16"},
            "hcr": hcr_settings.DEFAULTS.copy(), "username": "httptweak",
            "shared_ports": True, "shared_primary": list(SHARED_ROUTE_PORTS),
            "tls_name": None, "xray_networks": {}, "xray_paths": {}}

def default_credentials():
    return {"password": secrets.token_urlsafe(24), "uuid": str(uuid.uuid4())}

def xray_client(route, row, certificate, stream):
    server = {"address": row["host"], "port": row["port"]}
    if route in ("vless", "vmess"):
        user = {"id": row["uuid"]}
        if route == "vless":
            user["encryption"] = "none"
        else:
            user["alterId"] = 0
            user["security"] = "auto"
        outbound = {"protocol": XRAY[route], "settings": {"vnext": [dict(server, users=[user])]}}
    else:
        if route in ("socks", "http"):
            server["users"] = [{"user": row["username"], "pass": row["password"]}]
        else:
            server["password"] = row["password"]
        if route == "shadowsocks":
            server["method"] = row["cipher"]
        outbound = {"protocol": XRAY[route], "settings": {"servers": [server]}}
    if stream.get("security") == "tls":
        stream["tlsSettings"].update(serverName=row["xray_sni"], allowInsecure=False,
                    certificates=[{"usage": "verify", "certificate": certificate.strip().splitlines()}])
    outbound["streamSettings"] = stream
    return {"inbounds": [], "outbounds": [outbound]}

def xray_stream(name, settings):
    network = settings.get("xray_networks", {}).get(name, "tcp")
    path = settings.get("xray_paths", {}).get(name, "/tunnel")
    stream = {"network": network}
    if network == "grpc":
        stream["grpcSettings"] = {"serviceName": path.lstrip("/")}
    elif network != "tcp":
        key = {"ws": "wsSettings", "httpupgrade": "httpupgradeSettings", "xhttp": "xhttpSettings"}[network]
        stream[key] = {"path": path}
    if name in ("vless", "trojan", "socks", "http") or (name == "vmess" and network != "tcp"):
        stream.update(security="tls", tlsSettings={"minVersion": "1.2"})
        if name == "http":
            # Xray's HTTP proxy inbound reads HTTP/1.1, while its outbound follows negotiated ALPN.
            stream["tlsSettings"]["alpn"] = ["http/1.1"]
        elif network == "grpc":
            stream["tlsSettings"]["alpn"] = ["h2"]
    return stream

def payload_examples(path):
    request = f"{path} HTTP/1.1[crlf]Host: [host][crlf]"
    return {"websocket": "GET " + request + "Connection: Upgrade[crlf]Upgrade: websocket[crlf][crlf]",
            "get": "GET " + request + "[crlf]",
            "head": "HEAD " + request + "[crlf]",
            "post": "POST " + request + "Content-Length: 0[crlf][crlf]",
            "connect": "CONNECT [host]:[port] HTTP/1.1[crlf]Host: [host]:[port][crlf][crlf]",
            "split_get": "GET " + request + "[splitNoDelay][crlf]"}
