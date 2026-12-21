"""Pinned Soar identity and fixed local backend profiles."""
import base64
import json
import os
from pathlib import Path
import secrets
import subprocess

DEFAULT_PORTS = {'soar': 5305, 'soar_openvpn': 5341, 'soar_vless': 5342, 'soar_vmess': 5343}
KEY_FILE = 'soar.key'
PUBLIC_FILE = 'soar.pub'
REVISION = '8e947a7733796954418fbc0027d6f81ea8ec71fb'


def domain(c):
    return c.get('soar_domain', 'soar.' + c['domain'])


def public_key(seed):
    try:
        raw = base64.b64decode(seed, validate=True)
        if len(raw) != 32 or base64.b64encode(raw).decode() != seed: raise ValueError()
    except (ValueError, TypeError) as error:
        raise ValueError('Invalid saved Soar identity; restore an identity backup') from error
    der = bytes.fromhex('302e020100300506032b657004220420') + raw
    openssl = os.environ.get('HTTP_TWEAK_OPENSSL') or next((str(p) for p in [Path('/opt/homebrew/opt/openssl@3/bin/openssl'), Path('/usr/local/opt/openssl@3/bin/openssl')] if p.is_file()), 'openssl')
    process = subprocess.Popen([openssl, 'pkey', '-inform', 'DER', '-pubout', '-outform', 'DER'],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    result, _ = process.communicate(der)
    if process.returncode: raise ValueError('Unable to derive Soar public key')
    if len(result) != 44 or result[:12] != bytes.fromhex('302a300506032b6570032100'):
        raise ValueError('Invalid Soar public key response')
    return base64.b64encode(result[-32:]).decode()


def ensure_key(state):
    path = state / KEY_FILE
    if path.is_symlink(): raise ValueError('Unsafe Soar identity file')
    if not path.exists():
        with open(path, 'x', opener=lambda name, flags: os.open(name, flags, 0o600)) as out:
            out.write(base64.b64encode(secrets.token_bytes(32)).decode() + '\n')
    if not path.is_file(): raise ValueError('Unsafe Soar identity file')
    seed = path.read_text().strip()
    public = public_key(seed)
    saved = state / PUBLIC_FILE
    if saved.is_symlink() or saved.exists() and (not saved.is_file() or saved.read_text().strip() != public):
        raise ValueError('Saved Soar public key does not match its identity')
    if not saved.exists():
        with open(saved, 'x', opener=lambda name, flags: os.open(name, flags, 0o600)) as out: out.write(public + '\n')
    path.chmod(0o600); saved.chmod(0o600)
    return public


def contents(c, state, config):
    import matrix, usage_config
    for name, transport, zone, backend, _ in matrix.instances(c):
        if transport != 'soar': continue
        target = matrix.openvpn_target(c) if backend == 'openvpn' else '127.0.0.1:' + str(usage_config.backend(c, name, backend))
        value = {'listen': '127.0.0.1:' + str(c['ports'][name]), 'zone': zone,
                 'key_file': str(state / KEY_FILE), 'target': target}
        yield config / (name + '.json'), (json.dumps(value, indent=2) + '\n').encode()


def write_profiles(c, state, config, write):
    ensure_key(state)
    for path, data in contents(c, state, config): write(path, data.decode(), 0o640)
