#!/usr/bin/env python3
"""Apply Rumium's overlay to its pinned Chromium checkout, or audit anchors."""

import argparse
import base64
import binascii
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import subprocess
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
LOCK = json.loads((ROOT / 'upstream.json').read_text(encoding='utf-8'))
PIN = LOCK['chromium']['revision']


def replace(text, before, after):
    if text.count(before) != 1:
        raise ValueError(f'expected exactly one occurrence of {before!r}')
    return text.replace(before, after, 1)


def insert_after(before, addition):
    return before, before + addition


def insert_before(before, addition):
    return before, addition + before


def edits():
    changes = defaultdict(list)

    def add(path, *rules):
        changes[path].extend(rules)

    profile = 'chrome/browser/net/profile_network_context_service'
    add(profile + '.h',
        insert_after('#include <utility>\n', '#include <vector>\n'),
        insert_after('  raw_ptr<Profile> profile_;\n',
                     '  const std::vector<std::string> rumium_trust_hosts_;\n'))
    add(profile + '.cc',
        insert_before('#include "chrome/browser/net/system_network_context_manager.h"\n',
                     '#include "chrome/browser/net/rumium_profile_prefs.h"\n'),
        insert_after('    : profile_(profile),\n',
                     '      rumium_trust_hosts_(rumium::GetTrustHosts(profile)),\n'),
        insert_after('    user_prefs::PrefRegistrySyncable* registry) {\n',
                     '  registry->RegisterDictionaryPref(rumium::kSettingsPref);\n'),
        insert_before('  return additional_certificates;\n',
                      '  additional_certificates->rumium_exact_hosts = rumium_trust_hosts_;\n'))
    add('chrome/browser/net/BUILD.gn',
        insert_after('    "qwac_web_contents_observer.h",\n',
                     '    "rumium_preset.h",\n    "rumium_profile_prefs.h",\n'))
    add('chrome/browser/ui/webui/chrome_web_ui_configs.cc',
        insert_after('#include "chrome/browser/ui/webui/regional_capabilities_internals/regional_capabilities_internals_ui.h"\n',
                     '#include "chrome/browser/ui/webui/rumium_ui.h"\n'),
        insert_after('  auto& map = content::WebUIConfigMap::GetInstance();\n',
                     '  map.AddWebUIConfig(std::make_unique<rumium::TrustUIConfig>());\n'))
    add('chrome/browser/ui/webui/BUILD.gn',
        insert_after('    "chrome_web_ui_configs.cc",\n',
                     '    "rumium_resources.h",\n    "rumium_ui.h",\n'),
        insert_before('    "//chrome/browser/contextual_tasks:ui",\n'
                      '    "//chrome/browser/glic",\n'
                      '    "//chrome/browser/ui/webui/about",\n',
                      '    "//base",\n    "//chrome/browser/net",\n'
                      '    "//content/public/browser",\n'
                      '    "//services/network/public/mojom:mojom_content_security_policy",\n'))
    add('services/network/public/mojom/cert_verifier_service_updater.mojom',
        insert_after('  bool include_system_trust_store = true;\n',
                     '\n  // Exact DNS names allowed to use the Rumium build-time root.\n'
                     '  array<string> rumium_exact_hosts;\n'))
    add('services/cert_verifier/cert_verifier_creation.cc',
        insert_before('  instance_params->additional_trust_anchors =\n',
                      '  instance_params->rumium_exact_hosts =\n'
                      '      additional_certificates->rumium_exact_hosts;\n\n'))
    add('net/cert/cert_verify_proc.h',
        insert_after('    InstanceParams& operator=(InstanceParams&& other);\n',
                     '\n    std::vector<std::string> rumium_exact_hosts;\n'))
    add('net/BUILD.gn',
        insert_after('    "cert/root_cert_list_generated.h",\n',
                     '    "cert/rumium_host.h",\n    "cert/rumium_settings.h",\n    "cert/rumium_root.h",\n'))
    add('net/cert/cert_verify_proc_builtin.cc',
        insert_after('#include "net/cert/require_ct_delegate.h"\n',
                     '#include "net/cert/rumium_host.h"\n'
                     '#include "net/cert/rumium_root.h"\n'),
        ('      bssl::TrustStoreInMemory* additional_trust_store)\n'
         '      : system_trust_store_(system_trust_store),\n'
         '        additional_trust_store_(additional_trust_store) {\n',
         '      bssl::TrustStoreInMemory* additional_trust_store,\n'
         '      bssl::TrustStoreInMemory* rumium_store = nullptr)\n'
         '      : system_trust_store_(system_trust_store),\n'
         '        additional_trust_store_(additional_trust_store),\n'
         '        rumium_store_(rumium_store) {\n'
         '    if (rumium_store_) {\n'
         '      trust_store_.AddTrustStore(rumium_store_);\n'
         '    }\n'),
        insert_before('    return additional_trust_store_->GetTrust(trust_anchor).IsTrustAnchor() ||\n',
                      '    if (rumium_store_ && rumium_store_->GetTrust(trust_anchor).IsTrustAnchor()) {\n'
                      '      return true;\n'
                      '    }\n'),
        insert_after('  raw_ptr<bssl::TrustStoreInMemory> additional_trust_store_;\n',
                     '  raw_ptr<bssl::TrustStoreInMemory> rumium_store_;\n'),
        insert_after('  bssl::TrustStoreInMemory additional_trust_store_;\n',
                     '  const std::vector<std::string> rumium_hosts_;\n'
                     '  std::shared_ptr<const bssl::ParsedCertificate> rumium_root_;\n'),
        insert_after('      system_trust_store_(std::move(system_trust_store)),\n',
                     '      rumium_hosts_(instance_params.rumium_exact_hosts),\n'),
        insert_after('  DCHECK(system_trust_store_);\n',
                     '  if (!rumium_hosts_.empty()) {\n'
                     '    bssl::CertErrors errors;\n'
                     '    rumium_root_ = x509_util::CreateParsedCertificate(\n'
                     '        x509_util::CreateCryptoBuffer(rumium::kRootDer), &errors);\n'
                     '  }\n'),
        ('  CertVerifyProcTrustStore trust_store(system_trust_store_.get(),\n'
         '                                       &additional_trust_store_);\n',
         '  // Host-scoped trust never enters the shared verifier trust store.\n'
         '  bssl::TrustStoreInMemory rumium_store;\n'
         '  const bool use_rumium =\n'
         '      rumium_root_ && rumium::PermitsHost(rumium_hosts_, hostname);\n'
         '  if (use_rumium) {\n'
         '    rumium_store.AddCertificate(\n'
         '        rumium_root_, bssl::CertificateTrust::ForTrustAnchor()\n'
         '                          .WithEnforceAnchorConstraints()\n'
         '                          .WithEnforceAnchorExpiry());\n'
         '  }\n'
         '  CertVerifyProcTrustStore trust_store(system_trust_store_.get(),\n'
         '                                       &additional_trust_store_,\n'
         '                                       use_rumium ? &rumium_store : nullptr);\n'))
    add('net/spdy/spdy_session.cc',
        insert_after('#include "net/cert/ct_policy_status.h"\n',
                     '#include "net/cert/rumium_host.h"\n'
                     '#include "net/cert/rumium_root.h"\n'),
        insert_before('  if (!ssl_info.cert->VerifyNameMatch(new_hostname))\n',
                      '  // HTTP/3 also uses CanPool. A SAN for a second host cannot\n'
                      '  // extend Rumium trust through connection coalescing.\n'
                      '  if (!rumium::CanReuseSession(old_hostname, new_hostname,\n'
                      '                              ssl_info.public_key_hashes,\n'
                      '                              rumium::kRootSpkiSha256)) {\n'
                      '    return false;\n'
                      '  }\n\n'))
    return changes


def root_der(pem):
    m = re.fullmatch(rb'-----BEGIN CERTIFICATE-----\s+([A-Za-z0-9+/=\s]+)'
                     rb'-----END CERTIFICATE-----\s*', pem)
    if not m:
        raise ValueError('expected one PEM certificate')
    der = base64.b64decode(b''.join(m[1].split()), validate=True)
    if hashlib.sha256(der).hexdigest() != LOCK['root']['der_sha256']:
        raise ValueError('certificate fingerprint mismatch; investigate before updating the pin')
    return der


def download(url, limit):
    with urlopen(url, timeout=30) as response:
        if not response.geturl().startswith('https://'):
            raise ValueError(f'expected an HTTPS response for {url}')
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f'response larger than {limit} bytes: {url}')
    return data


def header(guard, includes, definitions):
    return (f'// Generated by Rumium. Do not edit.\n'
            f'#ifndef {guard}\n#define {guard}\n\n{includes}\n'
            f'namespace rumium {{\n{definitions}\n}}  // namespace rumium\n\n'
            f'#endif  // {guard}\n').encode()


def byte_array(name, data):
    lines = ['    ' + ', '.join(f'0x{byte:02x}' for byte in data[i:i + 12]) + ','
             for i in range(0, len(data), 12)]
    return (f'inline constexpr std::array<uint8_t, {len(data)}> {name} = {{\n' +
            '\n'.join(lines) + '\n};\n')


def generated(der):
    preset = json.loads((ROOT / 'presets/default.json').read_text(encoding='utf-8'))
    if (not isinstance(preset, list) or not 0 < len(preset) <= 256 or
        any(not isinstance(host, str) or len(host) > 253 or
            not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+'
                             r'[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?', host)
            for host in preset) or preset != sorted(set(preset))):
        raise ValueError('preset must contain sorted, unique, canonical DNS names')
    preset_defs = (f'inline constexpr std::array<std::string_view, {len(preset)}> '
                   f'kPresetHosts = {{\n' + ''.join(f'    "{name}",\n' for name in preset) + '};\n')
    preset_defs += f'inline constexpr char kRootFingerprint[] = "{LOCK["root"]["der_sha256"]}";\n'
    assets = []
    for filename, name in [('index.html', 'kTrustHtml'), ('trust.css', 'kTrustCss'), ('trust.js', 'kTrustJs')]:
        text = (ROOT / 'ui' / filename).read_text(encoding='utf-8')
        if ')rumium_asset"' in text:
            raise ValueError(f'unsafe C++ raw-string delimiter in {filename}')
        assets.append(f'inline constexpr char {name}[] = R"rumium_asset({text})rumium_asset";\n')
    return {
        'net/cert/rumium_root.h': header(
            'NET_CERT_RUMIUM_ROOT_H_', '#include <array>\n#include <cstdint>\n',
            byte_array('kRootDer', der) +
            byte_array('kRootSpkiSha256', bytes.fromhex(LOCK['root']['spki_sha256']))),
        'chrome/browser/net/rumium_preset.h': header(
            'CHROME_BROWSER_NET_RUMIUM_PRESET_H_',
            '#include <array>\n#include <string_view>\n', preset_defs),
        'chrome/browser/ui/webui/rumium_resources.h': header(
            'CHROME_BROWSER_UI_WEBUI_RUMIUM_RESOURCES_H_', '', ''.join(assets)),
    }


def patch_plan(read_base):
    changes = edits()

    def one(path):
        original = read_base(path)
        updated = original.decode('utf-8')
        try:
            for before, after in changes[path]:
                updated = replace(updated, before, after)
        except ValueError as error:
            raise ValueError(f'{path}: {error}') from error
        return path, (original, updated.encode('utf-8'))

    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(pool.map(one, changes))


def normalized(data):
    return data.replace(b'\r\n', b'\n')


def apply(src, files):
    def git(*args):
        return subprocess.check_output(['git', '-C', str(src), *args])

    if git('rev-parse', 'HEAD').decode().strip() != PIN:
        raise ValueError(f'checkout must be at pinned Chromium revision {PIN}')
    plan = patch_plan(lambda path: git('show', f'{PIN}:{path}'))
    for path, data in files.items():
        plan[path] = (None, data)
    for path, (original, updated) in plan.items():
        target = src / path
        if any(parent.is_symlink() for parent in [target, *target.parents]
               if parent == src or src in parent.parents):
            raise ValueError(f'refusing path with a symlink: {path}')
        current = normalized(target.read_bytes()) if target.exists() else None
        if current != original and current != updated:
            raise ValueError(f'refusing to overwrite a changed file: {path}')
    for path, (_, data) in plan.items():
        target = src / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    print(f'Applied Rumium overlay ({len(plan)} files) to {src}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--src', type=Path, help='Chromium src checkout at the pinned revision')
    mode.add_argument('--audit', action='store_true', help='check against pinned upstream files over HTTPS')
    parser.add_argument('--root-pem', type=Path, help='use a local copy of the public certificate')
    args = parser.parse_args()
    try:
        pem = (args.root_pem.read_bytes() if args.root_pem else
               download(LOCK['root']['source'], 16384))
        files = generated(root_der(pem))
        for path in sorted((ROOT / 'overlay').rglob('*.h')):
            files[path.relative_to(ROOT / 'overlay').as_posix()] = normalized(path.read_bytes())
        if args.audit:
            base_url = f'https://raw.githubusercontent.com/chromium/chromium/{PIN}/'
            patched = patch_plan(lambda path: download(base_url + path, 2 * 1024 * 1024))
            print(f'Pinned certificate verified; {len(patched)} Chromium files matched; '
                  f'{len(files)} new headers ready. No upstream files written.')
        else:
            apply(args.src.resolve(), files)
    except (OSError, ValueError, binascii.Error, subprocess.CalledProcessError) as error:
        parser.exit(1, f'Rumium: {error}\n')


if __name__ == '__main__':
    main()
