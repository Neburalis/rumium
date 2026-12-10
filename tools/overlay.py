#!/usr/bin/env python3
"""Apply Rumium's overlay to its pinned Chromium checkout, or audit anchors."""

import argparse
import base64
import binascii
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
LOCK = json.loads((ROOT / 'upstream.json').read_text(encoding='utf-8'))
PIN = LOCK['chromium']['revision']
MAC_THEME = 'chrome/app/theme/chromium/mac'
MAC_ICON_SIZES = (16, 32, 64, 128, 256, 512, 1024)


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

    add('chrome/app/theme/chromium/BRANDING',
        ('PRODUCT_FULLNAME=Chromium\nPRODUCT_SHORTNAME=Chromium\n',
         'PRODUCT_FULLNAME=Rumium\nPRODUCT_SHORTNAME=Rumium\n'),
        ('PRODUCT_INSTALLER_FULLNAME=Chromium Installer\nPRODUCT_INSTALLER_SHORTNAME=Chromium Installer\n',
         'PRODUCT_INSTALLER_FULLNAME=Rumium Installer\nPRODUCT_INSTALLER_SHORTNAME=Rumium Installer\n'))
    for plist in ('app-Info.plist', 'helper-alerts-Info.plist'):
        add(f'chrome/app/{plist}',
            ('\t<key>CFBundleIconFile</key>\n\t<string>app.icns</string>\n'
             '\t<key>CFBundleIconName</key>\n\t<string>AppIcon</string>\n',
             '\t<key>CFBundleIconFile</key>\n\t<string>RumiumIcon.icns</string>\n'
             '\t<key>CFBundleIconName</key>\n\t<string>RumiumIcon</string>\n'))
    add('chrome/BUILD.gn',
        ('  bundle_data("chrome_asset_catalog") {\n'
         '    sources = [ "app/theme/$branding_path_component/mac/Assets.car" ]\n',
         '  action("rumium_asset_catalog") {\n'
         '    script = "//build/toolchain/apple/compile_xcassets.py"\n'
         '    catalog = "app/theme/chromium/mac/Rumium.xcassets"\n'
         '    inputs = [\n'
         '      "$catalog/Contents.json",\n'
         '      "$catalog/RumiumIcon.appiconset/Contents.json",\n' +
         ''.join(f'      "$catalog/RumiumIcon.appiconset/appicon_{size}.png",\n'
                 for size in MAC_ICON_SIZES) +
         '    ]\n'
         '    outputs = [\n'
         '      "$target_gen_dir/Assets.car",\n'
         '      "$target_gen_dir/RumiumIcon.icns",\n'
         '    ]\n'
         '    args = [\n'
         '      "--target_os=mac",\n'
         '      "--minimum-deployment-target=$mac_deployment_target",\n'
         '      "--product-type=com.apple.product-type.application",\n'
         '      "--app-icon=RumiumIcon",\n'
         '      "--output=" + rebase_path(outputs[0], root_build_dir),\n'
         '      rebase_path(catalog, root_build_dir),\n'
         '    ]\n'
         '  }\n\n'
         '  bundle_data("chrome_asset_catalog") {\n'
         '    sources = get_target_outputs(":rumium_asset_catalog")\n'
         '    public_deps = [ ":rumium_asset_catalog" ]\n'))
    add('chrome/app/chromium_strings.grd', *[
        (f'<message name="{name}" desc="{description}" translateable="false">\n            Chromium\n',
         f'<message name="{name}" desc="{description}" translateable="false">\n            Rumium\n')
        for name, description in [('IDS_PRODUCT_NAME', 'The Chrome application name'),
                                  ('IDS_SHORT_PRODUCT_NAME', 'The Chrome application short name.')]])
    add('chrome/installer/linux/common/chromium-browser.info',
        ('MENUNAME="Chromium Web Browser"', 'MENUNAME="Rumium"'))
    add('chrome/install_static/chromium_install_modes.h',
        ('.base_app_name = L"Chromium",', '.base_app_name = L"Rumium",  '))
    add('chrome/android/java/res_chromium_base/values/channel_constants.xml',
        ('<string name="app_name" translatable="false">Chromium</string>',
         '<string name="app_name" translatable="false">Rumium</string>'))

    # URL-bar aliases use the existing WebUI origin and factory; rumium: gets
    # a parser and display isolation, not WebUI bindings or network access.
    add('chrome/common/url_constants.h',
        insert_after('inline constexpr char kChromeSearchScheme[] = "chrome-search";\n',
                     'inline constexpr char kRumiumScheme[] = "rumium";\n'))
    add('chrome/common/chrome_content_client.cc',
        insert_after('    schemes->standard_schemes.push_back(standard_scheme);\n',
                     '  schemes->standard_schemes.push_back(chrome::kRumiumScheme);\n'))
    add('chrome/browser/profiles/profile_io_data.cc',
        insert_after('      content::kChromeUIScheme,\n', '      chrome::kRumiumScheme,\n'))
    add('chrome/renderer/chrome_content_renderer_client.cc',
        insert_before('  WebSecurityPolicy::RegisterURLSchemeAsDisplayIsolated(native_scheme);\n',
                      '  WebSecurityPolicy::RegisterURLSchemeAsDisplayIsolated(\n'
                      '      WebString::FromAscii(chrome::kRumiumScheme));\n'))
    add('chrome/browser/chrome_content_browser_client.cc',
        insert_before('  // Rewrite chrome://omnibox to chrome://omnibox-internals, keeping the path,\n',
                      '  if (url->SchemeIs(chrome::kRumiumScheme)) {\n'
                      '    constexpr auto kAliases = base::MakeFixedFlatSet<std::string_view>(\n'
                      '        {"bookmarks", "downloads", "extensions", "flags", "history",\n'
                      '         "settings", "trust", "version"});\n'
                      '    if (!kAliases.contains(url->host()) || url->has_username() ||\n'
                      '        url->has_password() || url->has_port()) {\n'
                      '      return false;\n'
                      '    }\n'
                      '    GURL::Replacements replacements;\n'
                      '    replacements.SetSchemeStr(content::kChromeUIScheme);\n'
                      '    if (url->host() == "trust") {\n'
                      '      replacements.SetHostStr("rumium");\n'
                      '    }\n'
                      '    *url = url->ReplaceComponents(replacements);\n'
                      '  }\n\n'),
        insert_before('  // No need to actually reverse-rewrite the URL, but return true to update the\n'
                      '  // displayed URL when rewriting chrome://omnibox to\n',
                      '  if (url->SchemeIs(content::kChromeUIScheme) && url->host() == "rumium") {\n'
                      '    GURL::Replacements replacements;\n'
                      '    replacements.SetSchemeStr(chrome::kRumiumScheme);\n'
                      '    replacements.SetHostStr("trust");\n'
                      '    *url = url->ReplaceComponents(replacements);\n'
                      '    return true;\n'
                      '  }\n\n'))

    profile = 'chrome/browser/net/profile_network_context_service'
    # Restore the profile header on checkouts with the original snapshot-based policy.
    add(profile + '.h')
    add(profile + '.cc',
        insert_before('#include "chrome/browser/net/system_network_context_manager.h"\n',
                     '#include "chrome/browser/net/rumium_profile_prefs.h"\n'),
        insert_before('  pref_change_registrar_.Add(prefs::kCACertificates,\n',
                      '  if (rumium::IsEligibleProfile(profile_)) {\n'
                      '    pref_change_registrar_.Add(rumium::kSettingsPref,\n'
                      '                               schedule_update_cert_policy);\n'
                      '  }\n'),
        insert_after('    user_prefs::PrefRegistrySyncable* registry) {\n',
                     '  registry->RegisterDictionaryPref(rumium::kSettingsPref);\n'),
        insert_before('  return additional_certificates;\n',
                      '  additional_certificates->rumium_exact_hosts =\n'
                      '      rumium::GetTrustHosts(profile_);\n'))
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
                     '    "rumium_resources.h",\n    "rumium_ui.cc",\n    "rumium_ui.h",\n'),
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
    add('net/socket/ssl_client_socket.cc',
        insert_after('void SSLClientContext::OnCertVerifierChanged() {\n',
                     '  // A session ticket must not carry trust across verifier updates.\n'
                     '  if (ssl_client_session_cache_) {\n'
                     '    ssl_client_session_cache_->Flush();\n'
                     '  }\n'))
    add('net/quic/quic_session_pool.cc',
        ('  // Flush sessions if the CertCerifier configuration has changed.\n'
         '  MarkAllActiveSessionsGoingAway(kCertVerifierChanged);\n',
         '  // Do not resume a session with credentials from an older verifier.\n'
         '  ssl_config_generation_ = ssl_config_generation_generator_.GenerateNextId();\n'
         '  recent_crypto_config_map_.Clear();\n'
         '  MarkAllActiveSessionsGoingAway(kCertVerifierChanged);\n'))
    add('net/quic/quic_session_attempt.h',
        insert_after('  const raw_ptr<Delegate> delegate_;\n',
                     '  const uint64_t initial_ssl_config_generation_;\n'))
    add('net/quic/quic_session_attempt.cc',
        *[(f'    : delegate_(delegate),\n{next_member}',
           '    : delegate_(delegate),\n'
           '      initial_ssl_config_generation_(\n'
           '          pool()->ssl_config_generation_.GetUnsafeValue()),\n' + next_member)
          for next_member in ('      start_time_(base::TimeTicks::Now()),\n',
                              '      ip_endpoint_(std::move(proxy_peer_endpoint)),\n')],
        insert_after('int QuicSessionAttempt::DoConfirmConnection(int rv) {\n',
                     '  // An in-flight proof may complete after the verifier changes.\n'
                     '  if (rv == OK && initial_ssl_config_generation_ !=\n'
                     '                      pool()->ssl_config_generation_.GetUnsafeValue()) {\n'
                     '    auto* connection = session_->connection();\n'
                     '    ResetSession();\n'
                     '    connection->CloseConnection(\n'
                     '        quic::QUIC_CONNECTION_CANCELLED, "SSL configuration changed",\n'
                     '        quic::ConnectionCloseBehavior::SEND_CONNECTION_CLOSE_PACKET);\n'
                     '    rv = ERR_CERT_VERIFIER_CHANGED;\n'
                     '  }\n'))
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


def icon_paths():
    theme = 'chrome/app/theme/'
    for scale in ('100', '200'):
        for size in (16, 32):
            yield f'{theme}default_{scale}_percent/chromium/product_logo_{size}.png'
    for size in (16, 24, 32, 48, 64, 128, 256):
        prefix = f'{theme}default_100_percent/' if size in (16, 32) else theme
        yield f'{prefix}chromium/linux/product_logo_{size}.png'
    for size in (16, 24, 48, 64, 128, 256):
        yield f'{theme}chromium/product_logo_{size}.png'
    yield f'{theme}chromium/mac/app.icns'
    yield f'{theme}chromium/win/chromium.ico'
    for density in ('mdpi', 'hdpi', 'xhdpi', 'xxhdpi', 'xxxhdpi'):
        for name in ('app_icon', 'layered_app_icon', 'layered_app_icon_background'):
            yield f'chrome/android/java/res_chromium_base/mipmap-{density}/{name}.png'


def invert_icon(original):
    try:
        from PIL import Image, ImageOps
    except ImportError as error:
        raise ValueError('install Pillow from requirements.txt before applying the overlay') from error

    def invert(image):
        rgba = image.convert('RGBA')
        rgb = ImageOps.invert(rgba.convert('RGB'))
        rgb.putalpha(rgba.getchannel('A'))
        return rgb

    with Image.open(BytesIO(original)) as icon:
        output = BytesIO()
        if icon.format == 'ICO':
            sizes = sorted(icon.ico.sizes(), reverse=True)
            frames = [invert(icon.ico.getimage(size)) for size in sizes]
            frames[0].save(output, 'ICO', sizes=sizes, append_images=frames[1:])
        else:
            invert(icon).save(output, icon.format)
        return output.getvalue()


def mac_icon_catalog(read_base):
    # macOS uses the compiled asset catalog for modern app icons. Build our
    # catalog from the pinned Chromium artwork; the layered Chromium icon is
    # deliberately not included.
    source = f'{MAC_THEME}/Assets.xcassets'
    catalog = f'{MAC_THEME}/Rumium.xcassets'
    files = {f'{catalog}/Contents.json': read_base(f'{source}/Contents.json')}
    images = []
    for points in (16, 32, 128, 256, 512):
        for scale in (1, 2):
            images.append({'filename': f'appicon_{points * scale}.png',
                           'idiom': 'mac', 'scale': f'{scale}x',
                           'size': f'{points}x{points}'})
    iconset = f'{catalog}/RumiumIcon.appiconset'
    files[f'{iconset}/Contents.json'] = (json.dumps({
        'images': images, 'info': {'author': 'xcode', 'version': 1},
    }, indent=2) + '\n').encode()
    for size in MAC_ICON_SIZES:
        name = f'appicon_{size}.png'
        files[f'{iconset}/{name}'] = invert_icon(
            read_base(f'{source}/AppIcon.appiconset/{name}'))
    return files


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
        plan = dict(pool.map(one, changes))
        originals = dict(zip(icon_paths(), pool.map(read_base, icon_paths())))
    for path, original in originals.items():
        plan[path] = (original, invert_icon(original))
    for path, updated in mac_icon_catalog(read_base).items():
        plan[path] = (None, updated)
    return plan


def normalized(data):
    return data.replace(b'\r\n', b'\n')


def sha256(data):
    return hashlib.sha256(data).hexdigest()


# The first releases predate the overlay manifest. Only the exact bytes of
# previously emitted files (including the .cc split) qualify for migration.
LEGACY = {
    'chrome/browser/net/profile_network_context_service.h': {
        'c928b2736d743a6da785c8d9401b35da29726e016d450f2bf7e9ca1d02764757'},
    'chrome/browser/net/profile_network_context_service.cc': {
        'a2a6e2bd14db8fdf233a5e1f6ef67b6de65ce5b13bb44a66311716f43a53e45c'},
    'chrome/browser/ui/webui/BUILD.gn': {
        '379ea76ab65462a82eb77f4ddfb387c078be4c31062abcd8e1bb949a20894021'},
    'chrome/browser/ui/webui/rumium_resources.h': {
        '4fcb2364dc468170f76fce460338d574ad2b0d9245bedef9e88e79e6d355605d'},
    'chrome/browser/ui/webui/rumium_ui.h': {
        '447972fa40b75fcaa9f28cdeb0dfd4ded791e2048382521e488d7ed23ecd5baf'},
}


def apply(src, files):
    def git(*args):
        return subprocess.check_output(['git', '-C', str(src), *args])

    if git('rev-parse', 'HEAD').decode().strip() != PIN:
        raise ValueError(f'checkout must be at pinned Chromium revision {PIN}')
    plan = patch_plan(lambda path: git('show', f'{PIN}:{path}'))
    for path, data in files.items():
        plan[path] = (None, data)

    manifest = src / '.git' / 'rumium-overlay.json'
    if not manifest.parent.is_dir():
        manifest = Path(git('rev-parse', '--path-format=absolute', '--git-dir')
                        .decode().strip()) / manifest.name
    if manifest.is_symlink():
        raise ValueError(f'refusing a symlink: {manifest}')
    previous = json.loads(manifest.read_text(encoding='utf-8')) if manifest.exists() else {}
    previous = previous.get('files', {}) if previous.get('revision') == PIN else {}
    pending = {}
    for path, (original, updated) in plan.items():
        target = src / path
        if any(parent.is_symlink() for parent in [target, *target.parents]
               if parent == src or src in parent.parents):
            raise ValueError(f'refusing path with a symlink: {path}')
        current = target.read_bytes() if target.exists() else None
        if current is not None and Path(path).suffix not in {'.png', '.ico', '.icns'}:
            current = normalized(current)
        if current == updated:
            continue
        digest = sha256(current) if current is not None else None
        if current != original and not (digest and (
                digest == previous.get(path) or digest in LEGACY.get(path, set()))):
            raise ValueError(f'refusing to overwrite a changed file: {path}')
        pending[path] = updated
    for path, data in pending.items():
        target = src / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    manifest.write_text(json.dumps({
        'revision': PIN, 'files': {path: sha256(data) for path, (_, data) in plan.items()}
    }, indent=2) + '\n', encoding='utf-8')
    print(f'Applied Rumium overlay ({len(pending)} files updated) to {src}')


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
        overlay = ROOT / 'overlay'
        for path in sorted(overlay.rglob('*')):
            if path.is_file() and path.suffix in {'.cc', '.h'}:
                files[path.relative_to(overlay).as_posix()] = normalized(path.read_bytes())
        if args.audit:
            base_url = f'https://raw.githubusercontent.com/chromium/chromium/{PIN}/'
            patched = patch_plan(lambda path: download(base_url + path, 2 * 1024 * 1024))
            print(f'Pinned certificate verified; {len(patched)} Chromium files matched; '
                  f'{len(files)} new files ready. No upstream files written.')
        else:
            apply(args.src.resolve(), files)
    except (OSError, ValueError, binascii.Error, subprocess.CalledProcessError) as error:
        parser.exit(1, f'Rumium: {error}\n')


if __name__ == '__main__':
    main()
