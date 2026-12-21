"""Tunnel choices, listener assignments, and dependencies."""
from dataclasses import dataclass
from itertools import combinations
import ipaddress
import re

LOOPBACK = "127.0.0.1"
DNS_EGRESS_PORT = 19400
CARRIERS = ("slowdns", "slipstream", "masterdns", "soar")
STREAM_SSH = ("bhttp", "hcr")
SSH_FIELDS = {"ssh": "ssh_port", "ssh-ws": "websocket_port", "ssh-proxy": "http_proxy_port", "ssh-tls": "tls_port"}
OPENVPN_DIRECT = ("openvpn-tcp", "openvpn-udp")
XRAY = {"vless": "vless", "vmess": "vmess", "trojan": "trojan", "shadowsocks": "shadowsocks",
        "socks": "socks", "http": "http"}
DNS_BACKENDS = ("ssh", "openvpn", *XRAY)
XRAY_WRAPPERS = {f"{protocol}-payload{suffix}": (protocol, tls)
                 for protocol in XRAY for suffix, tls in (("", False), ("-tls", True))}
XRAY_STREAMS = ("tcp", "ws", "httpupgrade", "grpc", "xhttp")
XRAY_NATIVE = ("vless", "vmess", "trojan")
SHARED_HTTP_PORT = 80
SHARED_TLS_PORT = 443
SHARED_WS = {"ssh-ws": "/ssh", "openvpn-ws": "/openvpn"}
SHARED_TLS = {"ssh-tls": "ssh", "openvpn-tls": "openvpn-tls", "openvpn-wss": "openvpn-wss"}
SHARED_ROUTE_PORTS = {**dict.fromkeys(SHARED_WS, SHARED_HTTP_PORT), **dict.fromkeys(SHARED_TLS, SHARED_TLS_PORT)}
SHARED_RAW = ("ssh", "openvpn-tcp", *XRAY_NATIVE)
SHARED_SSH_PORT = 19280
SHARED_OPENVPN_WS_PORT = 19282
SHARED_XRAY_PORTS = {name: (19300 + 2 * index, 19301 + 2 * index) for index, name in enumerate(XRAY_NATIVE)}
GROUPS = {
    "ssh-family": (*SSH_FIELDS, *STREAM_SSH, *(f"{c}-ssh" for c in CARRIERS)),
    "openvpn-family": ("openvpn-tcp", "openvpn-udp", "openvpn-ws", "openvpn-wss", "openvpn-tls",
                       *(f"{c}-openvpn" for c in CARRIERS)),
    "openvpn-payload": ("openvpn-ws", "openvpn-wss"),
    "xray": (*XRAY, "hy2", "wireguard"),
    "xray-payload": tuple(XRAY_WRAPPERS),
    **{carrier: tuple(f"{carrier}-{backend}" for backend in DNS_BACKENDS) for carrier in CARRIERS},
}

@dataclass(frozen=True)
class Tunnel:
    name: str
    protocols: tuple
    port: int
    service: str

TUNNELS = {
    "ssh": Tunnel("SSH", ("tcp",), 2222, "ssh"),
    "ssh-ws": Tunnel("SSH WebSocket / HTTP payload", ("tcp",), 80, "ssh"),
    "ssh-proxy": Tunnel("SSH HTTP CONNECT", ("tcp",), 3128, "ssh"),
    "ssh-tls": Tunnel("SSH TLS / WSS", ("tcp",), 443, "ssh"),
    "bhttp": Tunnel("BHTTP v1 / v2 over SSH", ("tcp",), 8081, "bhttp"),
    "hcr": Tunnel("HCR plain / TLS over SSH", ("tcp",), 8880, "hcr"),
    "openvpn-tcp": Tunnel("OpenVPN TCP", ("tcp",), 1194, "openvpn-tcp"),
    "openvpn-udp": Tunnel("OpenVPN UDP", ("udp",), 1194, "openvpn-udp"),
    "openvpn-ws": Tunnel("OpenVPN HTTP payload / WebSocket", ("tcp",), 8082, "openvpn-ws"),
    "openvpn-wss": Tunnel("OpenVPN HTTPS payload / WSS", ("tcp",), 8443, "openvpn-wss"),
    "openvpn-tls": Tunnel("OpenVPN TCP over TLS", ("tcp",), 9443, "openvpn-tls"),
    "hy1": Tunnel("Hysteria 1", ("udp",), 36713, "hy1"),
    "hy2": Tunnel("Hysteria 2", ("udp",), 443, "hy2"),
    "vless": Tunnel("Xray VLESS", ("tcp",), 10001, "vless"),
    "vmess": Tunnel("Xray VMess", ("tcp",), 10002, "vmess"),
    "trojan": Tunnel("Xray Trojan", ("tcp",), 8444, "trojan"),
    "shadowsocks": Tunnel("Xray Shadowsocks", ("tcp", "udp"), 8388, "shadowsocks"),
    "socks": Tunnel("Xray authenticated SOCKS5", ("tcp",), 1080, "socks"),
    "http": Tunnel("Xray authenticated HTTP proxy", ("tcp",), 8118, "http"),
    "wireguard": Tunnel("WireGuard", ("udp",), 51820, "wireguard"),
}
for index, (route, (protocol, secure)) in enumerate(XRAY_WRAPPERS.items()):
    transport = "HTTPS payload / WSS" if secure else "HTTP payload / WebSocket"
    TUNNELS[route] = Tunnel(f"Xray {protocol} {transport}", ("tcp",), 20400 + index, route)
for carrier in CARRIERS:
    for backend in DNS_BACKENDS:
        key = f"{carrier}-{backend}"
        TUNNELS[key] = Tunnel(f"{carrier.title()} over {backend.upper()}", ("udp", "tcp"), 53, key)

def is_dns(route):
    return route.split("-")[0] in CARRIERS

def port_key(route):
    return "dns" if is_dns(route) else route

ALTERNATE_PORTS = {"ssh-proxy-alt": 8080, "openvpn-tcp-alt": 0, "openvpn-udp-alt": 0}
DEFAULT_PORTS = {port_key(route): spec.port for route, spec in TUNNELS.items()}
DEFAULT_PORTS.update(ALTERNATE_PORTS)
DEFAULT_PORTS["udpgw"] = 7300
DEFAULT_PORTS.update({"shared-http": SHARED_HTTP_PORT, "shared-tls": SHARED_TLS_PORT})
INTERNAL_PORTS = {"ssh-backend": 19223, "openvpn-backend": 19194,
                  **{f"{key}-backend": 19001 + index for index, key in enumerate(XRAY)}}
for index, route in enumerate(key for key in TUNNELS if is_dns(key)):
    INTERNAL_PORTS[route] = 15400 + index

def port_keys(route):
    alternate = f"{route}-alt"
    if ALTERNATE_PORTS.get(alternate):
        return port_key(route), alternate
    return (port_key(route),)

def alternate_port_owner(settings, route):
    ports = settings["ports"]
    chosen = settings["tunnels"]
    port = ports.get(f"{route}-alt", 0)
    if port and port == ports[route]:
        return "the primary listener"
    gateway_address = settings.get("shared_bind") or settings["bind"]
    if (route == "openvpn-tcp" and port == ports.get("shared-http", SHARED_HTTP_PORT) and shared_http(settings)
            and (settings["bind"] == gateway_address or "0.0.0.0" in (settings["bind"], gateway_address))):
        return "the shared port gateway"
    if (route == "openvpn-tcp" and port == ports["ssh-ws"] == 80 and "ssh-ws" in chosen
            and not shared_listener_port(settings, "ssh-ws")):
        return "ssh-ws"
    if route == "openvpn-udp" and port == ports["dns"] == 53 and any(map(is_dns, chosen)):
        return "the DNS tunnels"
    return None

def alternate_port(settings, route):
    return 0 if alternate_port_owner(settings, route) else settings["ports"].get(f"{route}-alt", 0)

def tunnel_services(settings, route):
    if shared_listener_port(settings, route):
        if route in ("ssh-ws", "ssh-tls"):
            backend = "ssh"
        elif route == "openvpn-tls":
            backend = "openvpn-tcp"
        else:
            backend = "shared-openvpn-ws"
        return [backend, "shared-gateway"]
    services = [TUNNELS[route].service]
    if route in ("openvpn-ws", "openvpn-wss") and route in shared_selection(settings):
        services.append("shared-openvpn-ws")
    if route in OPENVPN_DIRECT and alternate_port(settings, route):
        services.append(f"{route}-alt")
    return services

def shared_selection(settings):
    return set(settings["tunnels"]) if settings.get("shared_ports") else set()

def shared_http(settings):
    return bool(shared_selection(settings).intersection((*SHARED_WS, *XRAY_NATIVE)) or shared_raw(settings))

def shared_tls(settings):
    return bool(shared_selection(settings).intersection((*SHARED_TLS, *XRAY_NATIVE)))

def shared_raw(settings):
    route = settings.get("shared_raw")
    return route if route in shared_selection(settings) else None

def shared_listener_port(settings, route):
    port = SHARED_ROUTE_PORTS.get(route)
    if (port and route in shared_selection(settings) and
            (route in settings.get("shared_primary", ()) or settings["ports"][route] == port)):
        return port
    return None

def shared_domain(settings):
    domain = settings.get("shared_domain")
    if not domain:
        domain = settings["host"]
        if re.fullmatch(r"[0-9.]+", domain):
            domain = f"{domain.replace('.', '-')}.httptweak.invalid"
        elif "." not in domain:
            domain = f"{domain}.httptweak.invalid"
    domain = host_name(domain)
    if "." not in domain or len(domain) > 230 or re.fullmatch(r"[0-9.]+", domain):
        raise ValueError("Shared TLS needs a DNS name. Set --shared-domain vpn.example.net.")
    return domain

def pick(values, available):
    selected = set()
    for token in values:
        key = token.lower().strip()
        if key == "all":
            selected.update(available)
        elif key in GROUPS:
            selected.update(item for item in GROUPS[key] if item in available)
        elif key in available:
            selected.add(key)
        else:
            raise ValueError(f"Unknown tunnel {key!r}. Run 'list' to see the choices.")
    return [key for key in TUNNELS if key in selected]

def host_name(value):
    value = value.strip().lower().rstrip(".")
    try:
        return str(ipaddress.IPv4Address(value))
    except ValueError:
        if len(value) > 253 or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", x)
                                       for x in value.split(".")):
            raise ValueError("Enter a valid DNS hostname or IPv4 address")
        return value

def zones(settings):
    result = {}
    for key in settings["tunnels"]:
        carrier, _, backend = key.partition("-")
        if carrier not in CARRIERS:
            continue
        host = settings["host"]
        base = settings["zones"].get(carrier)
        if base is None:
            try:
                ipaddress.IPv4Address(host)
            except ipaddress.AddressValueError:
                base = f"{carrier}.{host}"
            else:
                raise ValueError(f"Set --zone {carrier}=your-domain.example when using an IPv4 server address.")
        base = host_name(base)
        prefix = {"openvpn": "o", "vless": "l", "vmess": "m", "trojan": "t", "shadowsocks": "s",
                  "socks": "k", "http": "h"}.get(backend, backend) if carrier in ("slipstream", "soar") else backend
        zone = base if backend == "ssh" else f"{prefix}-{base}"
        if "." not in zone or len(zone.split(".")[0]) > 63 or len(zone) > (33 if carrier == "slipstream" else 45 if carrier == "soar" else 253):
            raise ValueError(f"Invalid zone {zone} for {key}. Set a shorter zone with --zone {carrier}=example.net.")
        result[key] = zone
    for a, b in combinations(result.values(), 2):
        if a == b or a.endswith("." + b) or b.endswith("." + a):
            raise ValueError(f"DNS tunnel zones overlap ({a}, {b})")
    return result

def binding(settings, route):
    return f"{settings['bind']}:{settings['ports'][port_key(route)]}"

def shared_binding(settings, secure=False):
    address = settings.get("shared_bind") or settings["bind"]
    key, default = ("shared-tls", SHARED_TLS_PORT) if secure else ("shared-http", SHARED_HTTP_PORT)
    return f"{address}:{settings['ports'].get(key, default)}"

def layout(settings):
    """Map each enabled listener to its owning unit, protocol, address, and port."""
    chosen = settings["tunnels"]
    if any(f"{carrier}-{backend}" in chosen for carrier in CARRIERS for backend in (*XRAY, "ssh")):
        yield "dns-egress", "tcp", LOOPBACK, DNS_EGRESS_PORT
    public_dns = False
    for route in chosen:
        spec = TUNNELS[route]
        if is_dns(route):
            if not public_dns:
                yield "dns", "udp", settings["bind"], settings["ports"]["dns"]
                yield "dns", "tcp", settings["bind"], settings["ports"]["dns"]
                public_dns = True
            yield spec.service, "udp", LOOPBACK, INTERNAL_PORTS[route]
        elif not shared_listener_port(settings, route):
            address = "0.0.0.0" if route == "wireguard" else settings["bind"]
            for protocol in spec.protocols:
                yield spec.service, protocol, address, settings["ports"][route]
                if port := alternate_port(settings, route):
                    service = f"{route}-alt" if route in OPENVPN_DIRECT else spec.service
                    yield service, protocol, address, port
    shared = shared_selection(settings)
    if shared_http(settings):
        address, port = shared_binding(settings).split(":")
        yield "shared-gateway", "tcp", address, int(port)
    if shared_tls(settings):
        address, port = shared_binding(settings, secure=True).split(":")
        yield "shared-gateway", "tcp", address, int(port)
    if shared.intersection(("ssh-ws", "ssh-tls")) or shared_raw(settings) == "ssh":
        yield "ssh", "tcp", LOOPBACK, SHARED_SSH_PORT
    if shared.intersection(("openvpn-ws", "openvpn-wss")):
        yield "shared-openvpn-ws", "tcp", LOOPBACK, SHARED_OPENVPN_WS_PORT
    for route in shared.intersection(XRAY_NATIVE):
        for port in SHARED_XRAY_PORTS[route]:
            yield route, "tcp", LOOPBACK, port
    if set(chosen).intersection((*SSH_FIELDS, *STREAM_SSH, *(f"{c}-ssh" for c in CARRIERS))):
        yield "ssh", "tcp", LOOPBACK, settings["ports"]["udpgw"]
    if set(chosen).intersection((*STREAM_SSH, *(f"{c}-ssh" for c in CARRIERS))):
        yield "ssh", "tcp", LOOPBACK, INTERNAL_PORTS["ssh-backend"]
    if "openvpn-tcp" not in chosen and any(key in chosen for key in ("openvpn-ws", "openvpn-wss", "openvpn-tls", *(f"{c}-openvpn" for c in CARRIERS))):
        yield "openvpn-tcp", "tcp", LOOPBACK, INTERNAL_PORTS["openvpn-backend"]
    for backend in XRAY:
        carried = any(f"{carrier}-{backend}" in chosen for carrier in CARRIERS)
        wrapped = any(route in chosen and target == backend for route, (target, _) in XRAY_WRAPPERS.items())
        if backend not in chosen and (carried or wrapped):
            yield backend, "tcp", LOOPBACK, INTERNAL_PORTS[f"{backend}-backend"]

def validate(settings, available):
    import hcr_settings
    hcr_settings.validate(settings.get('hcr'))
    if host_name(settings["host"]) != settings["host"]:
        raise ValueError("Invalid hostname")
    ipaddress.IPv4Address(settings["bind"])
    if settings.get("shared_bind") is not None:
        ipaddress.IPv4Address(settings["shared_bind"])
    if len(settings["tunnels"]) != len(set(settings["tunnels"])) or set(settings["tunnels"]) - available:
        raise ValueError("Saved tunnel list contains duplicate or unavailable tunnels")
    if set(settings["ports"]) != DEFAULT_PORTS.keys():
        raise ValueError("Invalid saved port names")
    for key, port in settings["ports"].items():
        minimum = 0 if key in ALTERNATE_PORTS else 1
        if type(port) is not int or not minimum <= port <= 65535:
            raise ValueError(f"Port {key} must be between {minimum} and 65535")
    if settings["zones"].keys() - set(CARRIERS):
        raise ValueError("Zone names must be slowdns, slipstream, masterdns, or soar")
    if settings.get("shared_ports"):
        if settings.get("shared_raw") and not shared_raw(settings):
            raise ValueError("Enable the selected raw TCP tunnel or set --shared-raw none.")
        if shared_tls(settings):
            shared_domain(settings)
    zones(settings)
    seen = []
    for service, protocol, address, port in layout(settings):
        for old_service, old_protocol, old_address, old_port in seen:
            if (protocol, port) == (old_protocol, old_port) and (address == old_address or "0.0.0.0" in (address, old_address)):
                raise ValueError(f"{protocol.upper()} port {port} conflicts between {old_service} and {service}")
        seen.append((service, protocol, address, port))
