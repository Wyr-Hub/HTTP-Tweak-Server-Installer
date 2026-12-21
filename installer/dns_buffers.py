"""Own a minimum DNS socket ceiling while either HTTP Tweak installer uses it."""
import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import tempfile

MINIMUM = 4 << 20
NAMES = ('rmem_max', 'wmem_max')
OWNERS = ('managed', 'public')
PROC = Path('/proc/sys/net/core')
RUNTIME = Path('/run/httptweak-dns-buffers')


@contextmanager
def locked():
    RUNTIME.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = RUNTIME.lstat()
    if RUNTIME.is_symlink() or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise RuntimeError('DNS buffer state directory must be private and owned by the caller')
    path = RUNTIME / 'lock'
    fd = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    with os.fdopen(fd, 'r+') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def load():
    path = RUNTIME / 'state.json'
    if not path.exists():
        return {'version': 1, 'owners': [], 'limits': {}}
    if path.is_symlink():
        raise RuntimeError('Invalid DNS buffer ownership record')
    value = json.loads(path.read_text())
    if (not isinstance(value, dict) or set(value) != {'version', 'owners', 'limits'}
            or type(value['version']) is not int or value['version'] != 1 or not isinstance(value['owners'], list)
            or any(owner not in OWNERS for owner in value['owners'])
            or len(set(value['owners'])) != len(value['owners'])
            or not isinstance(value['limits'], dict) or set(value['limits']) - set(NAMES)):
        raise RuntimeError('Invalid DNS buffer ownership record')
    for record in value['limits'].values():
        if (not isinstance(record, dict) or set(record) != {'original', 'applied'}
                or type(record['original']) is not int or not 0 <= record['original'] < MINIMUM
                or type(record['applied']) is not int or record['applied'] != MINIMUM):
            raise RuntimeError('Invalid DNS buffer ownership record')
    return value


def save(value):
    fd, name = tempfile.mkstemp(prefix='.state-', dir=RUNTIME)
    try:
        with os.fdopen(fd, 'w') as handle:
            json.dump(value, handle, sort_keys=True)
            handle.write('\n')
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, RUNTIME / 'state.json')
    finally:
        Path(name).unlink(missing_ok=True)


def read(name):
    return int((PROC / name).read_text().strip())


def write(name, value):
    (PROC / name).write_text(str(value) + '\n')


def release(value, owner):
    value['owners'] = [item for item in value['owners'] if item != owner]
    if value['owners']:
        save(value)
        return
    # Preserve administrator changes made after our last application.
    for name, record in value['limits'].items():
        if read(name) == record['applied']:
            write(name, record['original'])
    (RUNTIME / 'state.json').unlink(missing_ok=True)


def ensure(owner):
    if owner not in OWNERS:
        raise ValueError('Unknown DNS buffer owner')
    with locked():
        value = load()
        changes = {}
        for name in NAMES:
            current = read(name)
            if current < 0:
                raise RuntimeError('Invalid kernel socket ceiling')
            if current < MINIMUM:
                # A new lower administrator setting becomes the restoration value.
                value['limits'][name] = {'original': current, 'applied': MINIMUM}
                changes[name] = MINIMUM
            elif current != value['limits'].get(name, {}).get('applied'):
                # We do not own an existing or subsequently increased ceiling.
                value['limits'].pop(name, None)
        if owner not in value['owners']:
            value['owners'].append(owner)
        # Persist intent first so interrupted applications remain recoverable.
        save(value)
        try:
            for name, target in changes.items():
                write(name, target)
        except BaseException:
            release(value, owner)
            raise


def restore(owner):
    if owner not in OWNERS:
        raise ValueError('Unknown DNS buffer owner')
    with locked():
        value = load()
        if owner in value['owners']:
            release(value, owner)


def unit(prefix, owner):
    if owner not in OWNERS:
        raise ValueError('Unknown DNS buffer owner')
    return f'''[Unit]
Description=HTTP Tweak DNS socket buffer ceilings
After=systemd-sysctl.service

[Service]
Type=oneshot
RemainAfterExit=yes
User=root
Group=root
ExecStart=/usr/bin/python3 {prefix}/dns_buffers.py --ensure --owner {owner}
ExecStop=/usr/bin/python3 {prefix}/dns_buffers.py --restore --owner {owner}
RuntimeDirectory=httptweak-dns-buffers
RuntimeDirectoryMode=0700
RuntimeDirectoryPreserve=yes
LimitNOFILE=infinity
TasksMax=infinity
NoNewPrivileges=true
PrivateTmp=true
ProtectHome=true
ProtectSystem=strict
ProtectKernelTunables=false
ReadWritePaths=/proc/sys/net/core /run/httptweak-dns-buffers
CapabilityBoundingSet=CAP_NET_ADMIN
TimeoutStartSec=15
TimeoutStopSec=15

[Install]
WantedBy=multi-user.target
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--ensure', action='store_true')
    action.add_argument('--restore', action='store_true')
    parser.add_argument('--owner', choices=OWNERS, required=True)
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error('Run as root')
    (ensure if args.ensure else restore)(args.owner)


if __name__ == '__main__':
    main()
