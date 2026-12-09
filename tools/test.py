#!/usr/bin/env python3
"""Run standalone policy checks and (optionally) check the preset on live TLS."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import tempfile

from overlay import ROOT, LOCK, download, root_der


def test_live():
    pem = download(LOCK['root']['source'], 16384)
    der = root_der(pem)
    public_key = subprocess.check_output(['openssl', 'x509', '-inform', 'DER', '-pubkey', '-noout'], input=der)
    spki = subprocess.check_output(['openssl', 'pkey', '-pubin', '-outform', 'DER'], input=public_key)
    if hashlib.sha256(spki).hexdigest() != LOCK['root']['spki_sha256']:
        raise ValueError('SPKI pin does not correspond to the locked certificate')
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cadata=pem.decode('ascii'))
    for host in json.loads((ROOT / 'presets/default.json').read_text()):
        with socket.create_connection((host, 443), timeout=12) as sock:
            with context.wrap_socket(sock, server_hostname=host) as tls:
                print(f'{host}: {tls.version()}, chain and hostname verified against the locked root')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', help='also verify current public TLS chains')
    parser.add_argument('--tmpdir', type=Path, help='parent for temporary test files')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='rumium-test-', dir=args.tmpdir) as temp:
        exe = Path(temp) / ('host-policy.exe' if os.name == 'nt' else 'host-policy')
        subprocess.run([os.environ.get('CXX', 'clang++'), '-std=c++20', '-Wall', '-Wextra', '-Werror',
                        '-I', str(ROOT / 'overlay'), str(ROOT / 'tests/host_policy_test.cc'),
                        '-o', str(exe)], check=True)
        subprocess.run([str(exe)], check=True)
        print('Host matching and session-reuse checks passed.')
    if args.live:
        test_live()


if __name__ == '__main__':
    main()
