#!/usr/bin/env python3
"""Standalone HTTP Tweak installer and management command."""
import argparse
import contextlib
import fcntl
import getpass
import grp
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time

from catalog import (ALTERNATE_PORTS, DEFAULT_PORTS, GROUPS, SHARED_HTTP_PORT, SHARED_RAW, SHARED_TLS,
                     SHARED_TLS_PORT, SHARED_WS, TUNNELS, XRAY_NATIVE, XRAY_STREAMS, alternate_port,
                     alternate_port_owner, host_name, is_dns, layout, pick, port_key, port_keys, shared_binding, shared_domain,
                     shared_http, shared_listener_port, shared_raw, shared_selection, shared_tls, tunnel_services,
                     validate, zones)
from deploy import (CONFIG, CURRENT, GROUP, IDENTITY, ROOT, STATE, UNIT_DIR, UNIT_PREFIX,
                    create_identity, default_credentials, default_settings, encoded, render, service_networks, unit_name)

SOURCE = Path(__file__).resolve().parent
BUNDLED = SOURCE.parent / "assets/linux-amd64"
BIN = ROOT / "bin"
CACHE = STATE / "verified-binaries"
SUMS = "SHA256SUMS.json"
LAUNCHER = Path("/usr/local/sbin/httptweak-server")
BASE_ASSETS = ("ssh-server", "dns-router", "dnstt-server", "hysteria-server",
               "hysteria2-server", "masterdns-server", "openvpn-ws", "slipstream-server", "xray")
STREAM_ASSETS = ("bhttp-server", "hcr-server")
STREAM_SUMS = "STREAM_SHA256SUMS.json"
SOAR_ASSETS = ("soar-server",)
SOAR_SUMS = "SOAR_SHA256SUMS.json"
DNS_EGRESS_ASSETS = ("dns-egress",)
DNS_EGRESS_SUMS = "DNS_EGRESS_SHA256SUMS.json"
CORE_ASSETS = (*BASE_ASSETS, *STREAM_ASSETS, *SOAR_ASSETS, *DNS_EGRESS_ASSETS)
PORT_KEYS = set(DEFAULT_PORTS)

class CommandError(RuntimeError):
    def __init__(self, command, code):
        super().__init__(f"{' '.join(map(str, command))} exited with status {code}")

def run(args, *, capture_output=False, input=None, check=True, env=None):
    result = subprocess.run(list(map(str, args)), capture_output=capture_output, input=input, text=True, env=env)
    if check and result.returncode:
        if capture_output and result.stderr.strip():
            print(result.stderr.strip(), file=sys.stderr)
        raise CommandError(args, result.returncode)
    return result

def system(action, names=(), *, check=True, quiet=False):
    if not names and action != "daemon-reload":
        return
    return run(["systemctl", action, *(unit_name(name) for name in names)], check=check, capture_output=quiet)

def live(names, action):
    return {name for name in names if system(action, [name], check=False, quiet=True).returncode == 0}

def write(path, content, mode=0o600, group=None):
    fd, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(content.encode() if isinstance(content, str) else content)
            os.fchmod(out.fileno(), mode)
            if group is not None:
                os.fchown(out.fileno(), 0, group)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)

def read(path):
    value = json.loads(path.read_text())
    if path.name == "settings":
        # Existing installs keep their listeners until an administrator opts in to the extra ports.
        legacy_ports = dict.fromkeys(ALTERNATE_PORTS, 0)
        value["ports"] = {**DEFAULT_PORTS, **legacy_ports, **value["ports"]}
    return value

def host_check():
    if os.geteuid() != 0:
        raise ValueError("Run this command with sudo.")
    if sys.platform != "linux" or os.uname().machine != "x86_64" or not Path("/run/systemd/system").is_dir():
        raise ValueError("Use an x86-64 Debian or Ubuntu server booted with systemd.")
    if not shutil.which("apt-get"):
        raise ValueError("This release uses Debian or Ubuntu package repositories.")

@contextlib.contextmanager
def locked():
    with open("/run/lock/httptweak-public.lock", "a", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield

def bootstrap():
    if LAUNCHER.exists() and (not LAUNCHER.is_symlink() or LAUNCHER.readlink() != ROOT / "manage.py"):
        raise ValueError(f"{LAUNCHER} is in use")
    try:
        group = grp.getgrnam(GROUP).gr_gid
    except KeyError:
        run(["groupadd", "--system", GROUP])
        group = grp.getgrnam(GROUP).gr_gid
    if run(["id", "-u", GROUP], check=False, capture_output=True).returncode != 0:
        run(["useradd", "--system", "--gid", GROUP, "--no-create-home", "--shell", "/usr/sbin/nologin", GROUP])
    for directory in (ROOT, BIN, CONFIG, STATE, IDENTITY):
        directory.mkdir(mode=0o750, exist_ok=True)
        os.chown(directory, 0, group)
        directory.chmod(0o750)
    return group

def digest(path):
    checksum = hashlib.sha256()
    with path.open("rb") as content:
        for block in iter(lambda: content.read(1024 * 1024), b""):
            checksum.update(block)
    return checksum.hexdigest()

def bundle_assets(directory):
    manifest = directory / SUMS
    if not manifest.is_file():
        raise ValueError("The binary manifest is missing. Extract a complete Linux installer bundle.")
    hashes = read(manifest)
    # Older update commands validate the original base/stream manifests before
    # launching the new installer. Keep those sets stable and extend separately.
    # The private verified cache records one combined manifest.
    if set(hashes) == set(BASE_ASSETS):
        for filename, names in ((STREAM_SUMS, STREAM_ASSETS), (SOAR_SUMS, SOAR_ASSETS),
                                (DNS_EGRESS_SUMS, DNS_EGRESS_ASSETS)):
            extra = directory / filename
            if not extra.is_file():
                raise ValueError("An engine manifest is missing: " + filename + ". Extract the complete updated bundle.")
            extra_hashes = read(extra)
            if set(extra_hashes) != set(names):
                raise ValueError("The engine manifest does not match this build: " + filename)
            hashes.update(extra_hashes)
    if set(hashes) != set(CORE_ASSETS):
        raise ValueError("The installer manifest does not match this build.")
    files = {}
    for name in CORE_ASSETS:
        source = directory / name
        if not source.is_file() or source.is_symlink():
            raise ValueError(f"Missing installer binary {name}")
        if hashes.get(name) != digest(source):
            raise ValueError(f"Checksum mismatch for {name}")
        files[name] = (source, hashes[name])
    return files

def provision_binaries(files, directory, mode):
    changed = []
    for name, (source, checksum) in files.items():
        target = directory / name
        if (target.is_symlink() or not target.is_file() or digest(target) != checksum
                or target.stat().st_mode & 0o777 != mode):
            write(target, source.read_bytes(), mode)
            changed.append(name)
    return changed

def copy_installer():
    if SOURCE == ROOT:
        return
    files = bundle_assets(BUNDLED)
    CACHE.mkdir(mode=0o700, exist_ok=True)
    provision_binaries(files, CACHE, 0o600)
    write(CACHE / SUMS, encoded({key: asset[1] for key, asset in files.items()}))
    provision_binaries(files, BIN, 0o755)
    for name in ("manage.py", "catalog.py", "deploy.py", "soar.py", "dns_buffers.py", "hcr_settings.py", "network.sh"):
        write(ROOT / name, (SOURCE / name).read_bytes(), 0o755 if name.endswith(".sh") or name == "manage.py" else 0o644)
    if not LAUNCHER.is_symlink():
        LAUNCHER.symlink_to(ROOT / "manage.py")

def binaries(verify_only=False):
    files = bundle_assets(CACHE)
    if verify_only:
        errors = []
        for name, (_, checksum) in files.items():
            target = BIN / name
            if target.is_symlink() or not target.is_file() or digest(target) != checksum or target.stat().st_mode & 0o777 != 0o755:
                errors.append(name)
        if errors:
            raise ValueError("Binaries missing or damaged: " + ", ".join(errors) + ". Run sudo httptweak-server repair.")
        print(f"Verified {len(files)} installed binaries and their local cache.")
        return []
    changed = provision_binaries(files, BIN, 0o755)
    print("Restored " + ", ".join(changed) + "." if changed else f"All {len(files)} binaries passed verification.")
    return changed

def repair(reinstall=False):
    changed = binaries()
    if changed or reinstall:
        apply(read(CURRENT / "settings"), read(CURRENT / "credentials"), grp.getgrnam(GROUP).gr_gid, recover_failed=True)
        print("Reapplied the saved settings and restarted the previously active services.")

def update(directory):
    folder = directory.expanduser().resolve()
    bundle_assets(folder / "assets/linux-amd64")
    installer = folder / "install.sh"
    if not installer.is_file() or not (folder / "installer/manage.py").is_file():
        raise ValueError("Use the folder containing install.sh from the extracted release.")
    run(["/bin/sh", installer])

def packages(settings, skip):
    selected = settings["tunnels"]
    required = {"openssl": "openssl", "ss": "iproute2", "ssh-keygen": "openssh-client"}
    if any("openvpn" in route for route in selected):
        required.update(openvpn="openvpn", iptables="iptables")
    if "wireguard" in selected:
        required.update(wg="wireguard-tools", iptables="iptables")
    missing = sorted({package for command, package in required.items() if not shutil.which(command)})
    if not missing:
        return
    if skip:
        raise ValueError("Missing Linux packages: " + ", ".join(missing))
    run(["apt-get", "update"])
    run(["apt-get", "install", "-y", "--no-install-recommends", *missing],
        env=dict(os.environ, DEBIAN_FRONTEND="noninteractive", NEEDRESTART_MODE="a"))

def profile_and_units(path, settings, credentials, group):
    services = {row[0] for row in layout(settings)}
    create_identity(settings, services, credentials, run, write)
    share_with_service = {"server.key", "server.crt", "ssh-host", "slowdns.key", "masterdns.key", "soar.key", "soar.pub"}
    for child in IDENTITY.iterdir():
        if child.is_file():
            shared = child.name in share_with_service or re.fullmatch(r"shared-[a-f0-9]{16}\.(key|crt)", child.name)
            os.chown(child, 0, group if shared else 0)
            child.chmod(0o640 if shared else 0o600)
    hashed = credentials.get("hashed")
    if hashed is None:
        hashed = run([BIN / "ssh-server", "hash-password"], input=credentials["password"] + "\n",
                     capture_output=True).stdout.strip()
        credentials["hashed"] = hashed
    files, units, profiles = render(settings, credentials, hashed)
    profile_dir = path / "clients"
    profile_dir.mkdir(mode=0o700)
    for name, content in profiles.items():
        write(profile_dir / name, content)
    for name, content in files.items():
        write(path / name, content, 0o640 if name.endswith(".json") else 0o600,
              group if name.endswith(".json") else None)
    write(path / "settings", encoded(settings))
    write(path / "credentials", encoded(credentials))
    write(path / "services", encoded(list(units)))
    for name, service in units.items():
        write(path / unit_name(name), service.unit(name), 0o644)
    if "ssh" in units:
        run([BIN / "ssh-server", "check-config", "-config", path / "ssh.json"], capture_output=True)
    if "shared-gateway" in units:
        run([BIN / "openvpn-ws", "shared", "-check", "-config", path / "shared-gateway.json"], capture_output=True)
    for name in sorted(set(units).intersection({"vless", "vmess", "trojan", "shadowsocks", "http", "socks"})):
        run([BIN / "xray", "run", "-test", "-config", path / (name + ".json")], capture_output=True)
    return units

def check_ports(settings):
    with contextlib.ExitStack() as stack:
        for name, proto, bind, port in layout(settings):
            sock = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_STREAM if proto == "tcp" else socket.SOCK_DGRAM))
            if proto == "tcp":
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((bind, port))
                if proto == "tcp":
                    sock.listen(1)
            except OSError as exc:
                raise ValueError(f"{name} cannot bind {proto.upper()} {bind}:{port} ({exc.strerror})") from exc

def check_network_routes(settings):
    selected = {name for name, _, _, _ in layout(settings)}
    pools = {name: (device, ipaddress.ip_network(subnet))
             for name, (device, subnet) in service_networks(settings).items()
             if name in settings.get("openvpn_subnets", {}) and name in selected}
    if not pools:
        return
    routes = json.loads(run(["ip", "-j", "-4", "route", "show", "table", "all"], capture_output=True).stdout)
    for route in routes:
        destination = route.get("dst", "default")
        if destination == "default":
            continue
        network = ipaddress.ip_network(destination, strict=False)
        for name, (device, pool) in pools.items():
            if route.get("dev") != device and pool.overlaps(network):
                raise ValueError(f"{name} pool {pool} overlaps host route {destination}; choose an unused --openvpn-subnet.")

def check_health(settings, names):
    expected = set((name, proto, port) for name, proto, _, port in layout(settings) if name in names)
    deadline = time.monotonic() + 18
    while True:
        active = live(names, "is-active")
        output = run(["ss", "-H", "-lntu"], capture_output=True).stdout
        listening = set((line.split()[0], line.split()[4].rsplit(":", 1)[-1]) for line in output.splitlines() if len(line.split()) > 4)
        missing = {item for item in expected if (item[1], str(item[2])) not in listening}
        if not missing and active == set(names):
            return
        if time.monotonic() >= deadline:
            failures = sorted(set(names) - active | {item[0] for item in missing})
            raise ValueError("Services did not start listening: " + ", ".join(failures) +
                             ". See journalctl -u " + unit_name(failures[0]) + " for details.")
        time.sleep(0.35)

def link_generation(path, old_units, new_units):
    if path is None:
        CURRENT.unlink(missing_ok=True)
    else:
        temporary = CONFIG / ".current-new"
        temporary.unlink(missing_ok=True)
        temporary.symlink_to(path.name, target_is_directory=True)
        os.replace(temporary, CURRENT)
    for name in set(old_units).union(new_units):
        target = UNIT_DIR / unit_name(name)
        if name in new_units:
            write(target, (path / unit_name(name)).read_bytes(), 0o644)
        else:
            target.unlink(missing_ok=True)
    system("daemon-reload")

def apply(settings, credentials, group, *, skip_packages=False, recover_failed=False):
    validate(settings, set(TUNNELS))
    service_networks(settings)
    packages(settings, skip_packages)
    if any("openvpn" in route for route in settings["tunnels"]) and not Path("/dev/net/tun").is_char_device():
        raise ValueError("OpenVPN requires /dev/net/tun.")
    old = CURRENT.resolve() if CURRENT.is_symlink() else None
    old_names = read(old / "services") if old else []
    old_enabled = live(old_names, "is-enabled")
    old_running = live(old_names, "is-active")
    failed = (live(old_names, "is-failed") & old_enabled) if recover_failed else set()
    stage = Path(tempfile.mkdtemp(prefix="generation-", dir=CONFIG))
    os.chown(stage, 0, group)
    stage.chmod(0o750)
    units = {}
    touched = False
    try:
        units = profile_and_units(stage, settings, credentials, group)
        for name in set(units) - set(old_names):
            if (UNIT_DIR / unit_name(name)).exists():
                raise ValueError(f"The systemd service {unit_name(name)} already exists.")
        touched = True
        system("stop", old_names)
        check_ports(settings)
        check_network_routes(settings)
        system("disable", sorted(old_enabled - units.keys()), quiet=True)
        link_generation(stage, old_names, units)
        additions = units.keys() - set(old_names)
        enable = sorted(additions | (old_enabled & units.keys()))
        start = sorted(additions | ((old_running | failed) & units.keys()))
        system("enable", enable, quiet=True)
        system("start", start)
        check_health(settings, start)
    except BaseException:
        if touched:
            print("Restoring the previous configuration.", file=sys.stderr)
            try:
                system("stop", list(units), check=False, quiet=True)
                system("disable", sorted(units.keys() - old_enabled), check=False, quiet=True)
                link_generation(old, units, old_names)
                system("enable", sorted(old_enabled), quiet=True)
                system("start", sorted(old_running))
                if old:
                    check_health(read(old / "settings"), sorted(old_running))
            except (OSError, ValueError, RuntimeError) as error:
                raise RuntimeError(f"Automatic recovery failed. Configuration backup at {old}: {error}") from error
        shutil.rmtree(stage)
        raise
    if old:
        shutil.rmtree(old)

def entries(values):
    return [item.strip() for value in values for item in value.split(",") if item.strip()]

def split_options(values, kind):
    for value in values:
        key, equal, item = value.partition("=")
        if not equal or not key or not item:
            raise ValueError(f"Use {kind} NAME=VALUE.")
        yield key.strip(), item.strip()

def set_port(settings, key, value):
    port = int(value)
    if port == shared_listener_port(settings, key):
        return
    settings["ports"][key] = port
    primary = settings.get("shared_primary", [])
    if key in primary:
        primary.remove(key)

def set_options(settings, args):
    import hcr_settings
    hcr = hcr_settings.validate(settings.get("hcr"))
    for key in hcr_settings.DEFAULTS:
        value = getattr(args, "hcr_" + key, None)
        if value is not None:
            hcr[key] = value
    settings["hcr"] = hcr_settings.validate(hcr)
    for name, subnet in split_options(args.openvpn_subnet, "--openvpn-subnet"):
        settings.setdefault("openvpn_subnets", {})[name] = subnet
    service_networks(settings)
    if args.shared_ports is not None:
        settings["shared_ports"] = args.shared_ports
    if args.shared_bind is not None:
        settings["shared_bind"] = args.shared_bind
    if args.shared_domain is not None:
        settings["shared_domain"] = host_name(args.shared_domain)
    if args.shared_raw is not None:
        settings["shared_raw"] = args.shared_raw if args.shared_raw != "none" else None
    if args.tls_name is not None:
        name = host_name(args.tls_name)
        if "." not in name or re.fullmatch(r"[0-9.]+", name):
            raise ValueError("Use a DNS hostname for --tls-name.")
        settings["tls_name"] = name
    networks = settings.setdefault("xray_networks", {})
    paths = settings.setdefault("xray_paths", {})
    for protocol, network in split_options(args.xray_network, "--xray-network"):
        if protocol not in XRAY_NATIVE or network not in XRAY_STREAMS:
            raise ValueError("Choose vless, vmess, or trojan and tcp, ws, httpupgrade, grpc, or xhttp.")
        networks[protocol] = network
    for protocol, path in split_options(args.xray_path, "--xray-path"):
        if protocol not in XRAY_NATIVE or not re.fullmatch(r"/[A-Za-z0-9._/-]{1,100}", path):
            raise ValueError("Use an absolute Xray path, such as --xray-path vless=/tunnel.")
        paths[protocol] = path
    for protocol, network in networks.items():
        if network == "grpc" and not re.fullmatch(r"/[A-Za-z0-9._-]{1,100}", paths.get(protocol, "/tunnel")):
            raise ValueError("A gRPC service name must be a single path segment.")
    for key, item in split_options(args.port, "--port"):
        if key not in PORT_KEYS:
            raise ValueError(f"Unknown port {key}. DNS carriers share the dns port.")
        set_port(settings, key, item)
    for key, item in split_options(args.zone, "--zone"):
        settings["zones"][key] = host_name(item)
    if args.username is not None:
        settings["username"] = args.username
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,31}", settings["username"]):
        raise ValueError("Use a username with up to 32 letters, digits, underscores, periods, or hyphens.")
    if args.bind is not None:
        settings["bind"] = args.bind

def configure_password(credentials, args):
    if args.password_stdin or args.rotate_password:
        password = (sys.stdin.readline().rstrip("\r\n") if args.password_stdin else
                    getpass.getpass("New tunnel password (leave blank to generate one): ") if sys.stdin.isatty() else "")
        password = password or default_credentials()["password"]
        if not 8 <= len(password.encode()) <= 72 or any(ord(char) < 32 or ord(char) == 127 for char in password):
            raise ValueError("Use a password of 8 to 72 bytes without control characters.")
        credentials["password"] = password
        credentials.pop("hashed", None)

def list_tunnels():
    print("Available tunnel selections\n")
    for number, (route, spec) in enumerate(TUNNELS.items(), 1):
        print(f"{number:>2}  {route:<20} {spec.name}")
    print("\nGroups: " + ", ".join(GROUPS) + ", all")

def choose(choices):
    list_tunnels()
    value = entries([input("\nTunnel names or numbers, separated by commas [ssh]: ").strip() or "ssh"])
    numbers = list(TUNNELS)
    return pick([numbers[int(name) - 1] if name.isdecimal() and 1 <= int(name) <= len(numbers) else name
                 for name in value], choices)

def print_plan(settings):
    print(f"HTTP Tweak Server  {settings['host']}\n")
    listeners = {service for service, _, _, _ in layout(settings)}
    for name, (_, subnet) in service_networks(settings).items():
        if name in listeners and name.startswith("openvpn-"):
            print(f"  {name} client pool: {subnet}")
    geo = zones(settings)
    if settings.get("tls_name"):
        print(f"  TLS server name: {settings['tls_name']}")
    for name in settings["tunnels"]:
        address = "0.0.0.0" if name == "wireguard" else settings["bind"]
        transport = "/".join(TUNNELS[name].protocols).upper()
        if port := shared_listener_port(settings, name):
            endpoint = shared_binding(settings, secure=port == SHARED_TLS_PORT)
            print(f"  {name:<21} {transport:<8} {endpoint} (shared; client port {port})")
            continue
        print(f"  {name:<21} {transport:<8} "
              f"{address}:{settings['ports'][port_key(name)]}" + (f"  {geo[name]}" if name in geo else ""))
        if port := alternate_port(settings, name):
            print(f"  {name + '-alt':<21} {transport:<8} {address}:{port}")
        elif owner := alternate_port_owner(settings, name):
            port = settings["ports"][name + "-alt"]
            print(f"  {name + '-alt':<21} {transport:<8} skipped (port {port} assigned to {owner})")
    if not settings["tunnels"]:
        print("  No tunnel listeners selected.")
    selected = shared_selection(settings)
    if shared_http(settings):
        paths = [path for route, path in SHARED_WS.items() if route in selected]
        paths.extend(f"/{route}" for route in XRAY_NATIVE if route in selected)
        print(f"\n  Shared TCP {SHARED_HTTP_PORT}   HTTP paths {', '.join(paths) or 'none'}")
        print(f"                 Gateway listener {shared_binding(settings)}")
        if raw := shared_raw(settings):
            print(f"                 Raw TCP {raw}")
    if shared_tls(settings):
        domain = shared_domain(settings)
        names = [name for route, name in SHARED_TLS.items() if route in selected]
        names.extend(f"{route}-{mode}" for route in XRAY_NATIVE if route in selected for mode in ("tls", "wss"))
        print(f"  Shared TCP {SHARED_TLS_PORT}  SNI {', '.join(f'{name}.{domain}' for name in names)}")
        print(f"                 Gateway listener {shared_binding(settings, secure=True)}")
def initial(args):
    choices = set(TUNNELS)
    if args.list:
        list_tunnels()
        return
    exists = (CURRENT / "settings").exists()
    settings = read(CURRENT / "settings") if exists else None
    if not exists:
        host = args.host
        if host is None and sys.stdin.isatty():
            host = input("Server DNS name or public IP: ")
        if not host:
            raise ValueError("Provide --host with the hostname or IPv4 address clients use.")
        settings = default_settings(host_name(host), args.bind or "0.0.0.0", [], DEFAULT_PORTS.copy())
    elif args.host is not None and host_name(args.host) != settings["host"]:
        raise ValueError("An existing installation keeps its certificate hostname.")
    if args.tunnels:
        settings["tunnels"] = pick(entries(args.tunnels), choices)
    elif not exists:
        if not sys.stdin.isatty():
            raise ValueError("Provide --tunnels ssh, --tunnels all, or your chosen tunnel names.")
        settings["tunnels"] = choose(choices)
        if args.shared_ports is None and (shared_http(settings) or shared_tls(settings)):
            answer = input("Share TCP ports 80 and 443 across supported tunnels? [Y/n]: ").strip().lower()
            if answer not in ("", "y", "yes", "n", "no"):
                raise ValueError("Enter yes or no.")
            args.shared_ports = answer not in ("n", "no")
        if args.shared_ports is not None:
            settings["shared_ports"] = args.shared_ports
        if shared_tls(settings) and args.shared_domain is None:
            args.shared_domain = input(f"TLS domain [{shared_domain(settings)}]: ").strip() or None
        if settings["shared_ports"] and args.shared_raw is None and set(settings["tunnels"]).intersection(SHARED_RAW):
            args.shared_raw = prompt_shared_raw()
        for key in dict.fromkeys(key for name in settings["tunnels"] for key in port_keys(name)):
            shared_port = shared_listener_port(settings, key)
            optional = " (0 to disable)" if key in ALTERNATE_PORTS else ""
            if shared_port:
                optional = " (shared by default)"
            value = input(f"Port for {key}{optional} [{shared_port or settings['ports'][key]}]: ").strip()
            if value and int(value) != shared_port:
                set_port(settings, key, value)
        for carrier in ("slowdns", "slipstream", "masterdns", "soar"):
            if any(route.startswith(carrier + "-") for route in settings["tunnels"]):
                zone = input(f"{carrier.title()} base zone [{carrier}.{settings['host']}]: ").strip()
                if zone:
                    settings["zones"][carrier] = host_name(zone)
    set_options(settings, args)
    validate(settings, choices)
    print_plan(settings)
    if args.plan:
        return
    credentials = read(CURRENT / "credentials") if exists else default_credentials()
    configure_password(credentials, args)
    group = bootstrap()
    copy_installer()
    apply(settings, credentials, group, skip_packages=args.skip_packages)
    print("\nSetup complete. Run sudo httptweak-server to manage tunnels and export client profiles.")

def status(settings):
    print_plan(settings)
    units = read(CURRENT / "services")
    running = live(units, "is-active")
    print("\nTunnel                 Status")
    for route in settings["tunnels"]:
        required = set(tunnel_services(settings, route))
        if is_dns(route):
            required.add("dns")
        print(f"  {route:<21} {'running' if required <= running else 'stopped'}")
    if "shared-gateway" in units:
        print(f"\nShared port gateway is {'running' if 'shared-gateway' in running else 'stopped'}.")
    print(f"\nPrivate client profiles: {CURRENT / 'clients'}")

def set_selection(settings, choices, args):
    if args.set_tunnels is not None:
        settings["tunnels"] = pick(entries([args.set_tunnels]), choices)
    selected = set(settings["tunnels"])
    selected.update(pick(entries(args.enable), choices))
    selected.difference_update(pick(entries(args.disable), choices))
    settings["tunnels"] = [name for name in TUNNELS if name in selected]

def configure(args):
    settings = read(CURRENT / "settings")
    credentials = read(CURRENT / "credentials")
    set_selection(settings, set(TUNNELS), args)
    set_options(settings, args)
    validate(settings, set(TUNNELS))
    if args.plan:
        print_plan(settings)
        return
    configure_password(credentials, args)
    apply(settings, credentials, grp.getgrnam(GROUP).gr_gid, skip_packages=args.skip_packages)
    status(settings)

def export(target, settings):
    source = CURRENT / "clients"
    if target.exists() or target.is_symlink():
        raise ValueError("Choose a new export directory.")
    target.mkdir(mode=0o700, parents=False)
    try:
        for path in source.iterdir():
            write(target / path.name, path.read_bytes())
        write(target / "README.txt", f"""HTTP Tweak client profiles for {settings['host']}

Every JSON file shows the settings for its named tunnel.
OpenVPN: import the .ovpn, then fill in the username and password from the matching JSON.
OpenVPN HTTP: enable Payload. For HTTPS also enable TLS and set server name (SNI).
OpenVPN TLS: enable TLS with the exported SNI and leave Payload off.
SSH: fill in the username and password. Set the UDPGW address where supported.
DNS: choose the carrier and backend, and set the carrier zone, key/certificate, and DNS endpoint.
Use the DNS resolver port shown in the JSON. Recursive NS delegation requires UDP port 53.
Use the -xray.json profiles for Xray transport settings and certificate trust.
For Xray payload routes, put the exported payload and optional TLS settings in the tweak.
Shared port profiles begin with shared-. Trust shared-tls.crt for shared TLS or WSS.
Hysteria 2 includes a certificate pin in its URI.
WireGuard: import wireguard.conf in the WireGuard tunnel editor. Each installation creates one peer.
Keep this directory private. Re-export after changing a port or credential.
""")
    except BaseException:
        shutil.rmtree(target)
        raise
    print(f"Exported private client profiles to {target}")

def service_action(action, route, settings):
    if route == "all":
        services = read(CURRENT / "services")
    else:
        if route not in settings["tunnels"]:
            raise ValueError(f"{route!r} is not installed.")
        services = tunnel_services(settings, route)
        if "shared-gateway" in services:
            services.remove("shared-gateway")
        if action != "stop" and is_dns(route):
            services.append("dns")
    system(action, services)
    if action != "stop":
        if shared_listener_port(settings, route):
            system("start", ["shared-gateway"])
            services.append("shared-gateway")
        check_health(settings, services)
    status(settings)

def prompt_shared_raw():
    choices = ", ".join((*SHARED_RAW, "none"))
    raw = input(f"Raw TCP tunnel on port 80 ({choices}) [none]: ").strip().lower() or "none"
    if raw not in (*SHARED_RAW, "none"):
        raise ValueError(f"Choose one of {choices}.")
    return raw

def menu(settings, parser):
    while True:
        print("\nHTTP Tweak Server\n"
              "  1  Status and listener ports\n"
              "  2  Change a port\n"
              "  3  Select installed tunnels\n"
              "  4  Change username or password\n"
              "  5  Export client profiles\n"
              "  6  Start, stop, or restart a service\n"
              "  7  Verify or repair binaries, reinstall, or update\n"
              "  8  Set Xray transport and path\n"
              "  9  Configure shared ports 80 and 443\n"
              "  0  Exit")
        try:
            choice = input("Choose an option: ").strip()
            if choice == "0":
                return
            if choice == "1":
                status(settings)
            elif choice == "2":
                print_plan(settings)
                key = input("Tunnel port name (dns for DNS carriers): ").strip()
                hint = " (0 to disable)" if key in ALTERNATE_PORTS else ""
                value = input(f"New port{hint}: ").strip()
                configure(parser.parse_args(["configure", "--port", f"{key}={value}"]))
            elif choice == "3":
                selected = choose(set(TUNNELS))
                configure(parser.parse_args(["configure", "--set-tunnels", ",".join(selected)]))
            elif choice == "4":
                user = input(f"Tunnel username [{settings['username']}]: ").strip() or settings["username"]
                configure(parser.parse_args(["configure", "--username", user, "--rotate-password"]))
            elif choice == "5":
                export(Path(input("New directory for private files: ").strip()).expanduser(), settings)
            elif choice == "6":
                action = input("Action (start, stop, restart): ").strip().lower()
                if action not in ("start", "stop", "restart"):
                    raise ValueError("Choose start, stop, or restart.")
                service_action(action, input("Tunnel name or all: ").strip(), settings)
            elif choice == "7":
                action = input("Action (verify, repair, reinstall, update): ").strip().lower()
                if action == "verify":
                    binaries(verify_only=True)
                elif action in ("repair", "reinstall"):
                    repair(reinstall=action == "reinstall")
                elif action == "update":
                    return Path(input("Folder containing the new install.sh: ").strip())
                else:
                    raise ValueError("Choose verify, repair, reinstall, or update.")
            elif choice == "8":
                protocol = input("Xray protocol (vless, vmess, trojan): ").strip().lower()
                network = input("Network (tcp, ws, httpupgrade, grpc, xhttp): ").strip().lower()
                path = input("Path or gRPC service name, prefixed with / [unchanged]: ").strip()
                options = ["configure", "--xray-network", f"{protocol}={network}"]
                if path:
                    options += ["--xray-path", f"{protocol}={path}"]
                configure(parser.parse_args(options))
            elif choice == "9":
                enabled = bool(settings.get("shared_ports"))
                answer = input(f"Enable shared ports? [{'Y/n' if enabled else 'y/N'}]: ").strip().lower()
                if answer not in ("", "y", "yes", "n", "no"):
                    raise ValueError("Enter yes or no.")
                if answer in ("y", "yes") or (not answer and enabled):
                    options = ["configure", "--shared-ports", "--shared-raw", prompt_shared_raw()]
                    domain = input("TLS domain [use saved domain or server hostname]: ").strip()
                    if domain:
                        options += ["--shared-domain", domain]
                else:
                    options = ["configure", "--no-shared-ports"]
                configure(parser.parse_args(options))
            else:
                print("Choose a number from the menu.")
            settings = read(CURRENT / "settings")
        except (ValueError, OSError, RuntimeError) as error:
            print(f"Error: {error}", file=sys.stderr)

def settings_args(parser):
    parser.add_argument("--hcr-max-download-frame", type=int, help="HCR frame limit, 1–262140 bytes (default 16384)")
    parser.add_argument("--hcr-download-poll-timeout-seconds", type=int, help="HCR poll timeout, 1–14 seconds (default 8)")
    parser.add_argument("--hcr-diagnostics-interval-seconds", type=int, help="HCR path diagnostics, 0 or 10–300 seconds (default 0)")
    parser.add_argument("--bind", metavar="IPV4", help="IPv4 listen address")
    parser.add_argument("--tls-name", metavar="DNS-NAME", help="TLS/SNI name for a fresh installation")
    shared = parser.add_mutually_exclusive_group()
    shared.add_argument("--shared-ports", dest="shared_ports", action="store_true", default=None,
                        help="Share TCP ports 80 and 443 across supported tunnels (default on fresh installs)")
    shared.add_argument("--no-shared-ports", dest="shared_ports", action="store_false",
                        help="Turn off the shared port gateway")
    parser.add_argument("--shared-domain", metavar="DNS-NAME", help="Base name for shared TLS hostnames")
    parser.add_argument("--shared-bind", metavar="IPV4",
                        help="Shared gateway listen address (defaults to --bind); use 127.0.0.1 behind nginx")
    parser.add_argument("--shared-raw", choices=("none", *SHARED_RAW), help="One raw TCP tunnel on shared port 80")
    parser.add_argument("--xray-network", action="append", default=[], metavar="PROTOCOL=NETWORK",
                        help="VLESS, VMess, or Trojan network (tcp, ws, httpupgrade, grpc, xhttp)")
    parser.add_argument("--xray-path", action="append", default=[], metavar="PROTOCOL=/PATH",
                        help="HTTP transport path or gRPC service name")
    parser.add_argument("--openvpn-subnet", action="append", default=[], metavar="SERVICE=CIDR",
                        help="Private client pool (/16 through /24), e.g. openvpn-tcp=10.80.0.0/16")
    parser.add_argument("--port", action="append", default=[], metavar="NAME=PORT",
                        help="Set a listener port; shared-http/shared-tls change gateway backends, keeping client ports 80/443. "
                             "Use 0 to disable an alternate listener.")
    parser.add_argument("--zone", action="append", default=[], metavar="CARRIER=DOMAIN", help="Set a base DNS tunnel zone")
    parser.add_argument("--username", help="Set the shared tunnel username")
    parser.add_argument("--plan", action="store_true", help="Preview listener changes")
    parser.add_argument("--skip-packages", action="store_true", help="Use already-installed OS packages")
    password = parser.add_mutually_exclusive_group()
    password.add_argument("--rotate-password", action="store_true", help="Prompt for a password or generate one")
    password.add_argument("--password-stdin", action="store_true", help="Read the new password from standard input")

def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(prog="httptweak-server", description="Install and manage HTTP Tweak tunnels.")
    commands = parser.add_subparsers(dest="command")
    install = commands.add_parser("install", help="Install selected tunnels")
    install.add_argument("--host", help="Hostname or IPv4 address clients connect to")
    install.add_argument("--tunnels", action="append", help="Tunnel names or groups separated by commas")
    install.add_argument("--list", action="store_true", help="List tunnel selections")
    settings_args(install)
    edit = commands.add_parser("configure", help="Change installed tunnels, listener ports, or credentials")
    edit.add_argument("--set-tunnels", help="Replace the entire selection with a comma-separated list")
    edit.add_argument("--enable", action="append", default=[], help="Add named tunnels")
    edit.add_argument("--disable", action="append", default=[], help="Remove named tunnels")
    settings_args(edit)
    commands.add_parser("list", help="List tunnel selections")
    commands.add_parser("status", help="Show ports and service status")
    commands.add_parser("verify", help="Check installed and cached binary checksums")
    commands.add_parser("repair", help="Restore missing or damaged binaries from the local cache")
    commands.add_parser("reinstall", help="Restore binaries and recreate services from saved settings")
    commands.add_parser("update", help="Update from a newer extracted installer bundle").add_argument("directory", type=Path)
    out = commands.add_parser("export", help="Write client profiles to a new private directory")
    out.add_argument("directory", type=Path)
    for action in ("start", "stop", "restart"):
        commands.add_parser(action, help=f"{action.title()} an installed tunnel or all services").add_argument("tunnel")
    args = parser.parse_args()
    if args.command == "list":
        list_tunnels()
        return
    if args.command == "install" and (args.plan or args.list):
        initial(args)
        return
    host_check()
    if args.command == "install":
        with locked():
            initial(args)
        return
    if not (CURRENT / "settings").exists():
        raise ValueError("Run sudo ./install.sh first.")
    if args.command == "update":
        update(args.directory)
        return
    if args.command in (None, "status"):
        if args.command is None and sys.stdin.isatty():
            while True:
                with locked():
                    directory = menu(read(CURRENT / "settings"), parser)
                if directory is None:
                    break
                try:
                    update(directory)
                except (ValueError, OSError, RuntimeError) as error:
                    print(f"Error: {error}", file=sys.stderr)
        else:
            with locked():
                status(read(CURRENT / "settings"))
        return
    with locked():
        settings = read(CURRENT / "settings")
        if args.command == "configure":
            configure(args)
        elif args.command == "export":
            export(args.directory.expanduser(), settings)
        elif args.command == "verify":
            binaries(verify_only=True)
        elif args.command in ("repair", "reinstall"):
            repair(reinstall=args.command == "reinstall")
        else:
            service_action(args.command, args.tunnel, settings)

if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)
    except (EOFError, KeyboardInterrupt):
        sys.exit(130)
