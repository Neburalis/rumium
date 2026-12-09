// Copyright 2026 The Rumium Authors
// Use of this source code is governed by a BSD-style license in the Rumium repository.

#ifndef CHROME_BROWSER_UI_WEBUI_RUMIUM_UI_H_
#define CHROME_BROWSER_UI_WEBUI_RUMIUM_UI_H_

#include <memory>
#include <optional>
#include <string>
#include <string_view>
#include <utility>

#include "base/containers/span.h"
#include "base/functional/bind.h"
#include "base/json/json_reader.h"
#include "base/memory/ref_counted_memory.h"
#include "base/values.h"
#include "chrome/browser/net/rumium_profile_prefs.h"
#include "chrome/browser/ui/webui/rumium_resources.h"
#include "content/public/browser/web_contents.h"
#include "content/public/browser/web_ui.h"
#include "content/public/browser/web_ui_controller.h"
#include "content/public/browser/web_ui_data_source.h"
#include "content/public/browser/web_ui_message_handler.h"
#include "content/public/browser/webui_config.h"
#include "content/public/common/url_constants.h"
#include "services/network/public/mojom/content_security_policy.mojom-shared.h"

namespace rumium {

inline constexpr char kWebUIHost[] = "rumium";

class TrustMessageHandler final : public content::WebUIMessageHandler {
 public:
  void RegisterMessages() override {
    web_ui()->RegisterMessageCallback(
        "rumiumGet", base::BindRepeating(&TrustMessageHandler::Get,
                                         base::Unretained(this)));
    web_ui()->RegisterMessageCallback(
        "rumiumPreview", base::BindRepeating(&TrustMessageHandler::Validate,
                                             base::Unretained(this), false));
    web_ui()->RegisterMessageCallback(
        "rumiumApply", base::BindRepeating(&TrustMessageHandler::Validate,
                                           base::Unretained(this), true));
  }

 private:
  Profile* GetProfile() {
    return Profile::FromBrowserContext(
        web_ui()->GetWebContents()->GetBrowserContext());
  }

  void Get(const base::ListValue& args) {
    if (args.size() != 1 || !args[0].is_string()) {
      return;
    }
    AllowJavascript();
    if (!IsEligibleProfile(GetProfile())) {
      RejectJavascriptCallback(args[0], "Настройки доступны в обычном профиле.");
      return;
    }
    base::ListValue preset;
    for (std::string_view name : kPresetHosts) {
      preset.Append(name);
    }
    base::DictValue state;
    state.Set("settings", GetSettings(GetProfile()));
    state.Set("preset_hosts", std::move(preset));
    state.Set("root_fingerprint", kRootFingerprint);
    ResolveJavascriptCallback(args[0], state);
  }

  void Validate(bool apply, const base::ListValue& args) {
    if (args.size() != 2 || !args[0].is_string()) {
      return;
    }
    AllowJavascript();
    if (!IsEligibleProfile(GetProfile()) || !args[1].is_string() ||
        args[1].GetString().size() > kMaxSettingsBytes) {
      RejectJavascriptCallback(args[0], "Настройки недоступны или слишком велики.");
      return;
    }
    auto parsed = base::JSONReader::ReadDict(args[1].GetString(),
                                           base::JSON_PARSE_RFC);
    auto validated = parsed ? ValidateSettings(*parsed) : std::nullopt;
    if (!validated) {
      RejectJavascriptCallback(
          args[0], "Нужен JSON формата Rumium v1 и до 256 точных DNS-имён. "
                   "Адреса IP, URL, маски и порты не принимаются.");
      return;
    }
    if (apply) {
      GetProfile()->GetPrefs()->SetDict(kSettingsPref, validated->Clone());
    }
    ResolveJavascriptCallback(args[0], *validated);
  }
};

class TrustUI final : public content::WebUIController {
 public:
  explicit TrustUI(content::WebUI* web_ui) : WebUIController(web_ui) {
    auto* source = content::WebUIDataSource::CreateAndAdd(
        web_ui->GetWebContents()->GetBrowserContext(), kWebUIHost);
    source->OverrideContentSecurityPolicy(
        network::mojom::CSPDirectiveName::DefaultSrc, "default-src 'none';");
    source->OverrideContentSecurityPolicy(
        network::mojom::CSPDirectiveName::ScriptSrc,
        "script-src chrome://resources 'self';");
    source->OverrideContentSecurityPolicy(
        network::mojom::CSPDirectiveName::StyleSrc, "style-src 'self';");
    source->SetRequestFilter(
        base::BindRepeating([](const std::string&) { return true; }),
        base::BindRepeating([](const std::string& path,
                              content::WebUIDataSource::GotDataCallback reply) {
          std::string_view body;
          if (path.empty() || path == "index.html") {
            body = kTrustHtml;
          } else if (path == "trust.js") {
            body = kTrustJs;
          } else if (path == "trust.css") {
            body = kTrustCss;
          } else {
            std::move(reply).Run(nullptr);
            return;
          }
          std::move(reply).Run(base::MakeRefCounted<base::RefCountedStaticMemory>(
              base::as_byte_span(body)));
        }));
    web_ui->AddMessageHandler(std::make_unique<TrustMessageHandler>());
  }
};

class TrustUIConfig final : public content::DefaultWebUIConfig<TrustUI> {
 public:
  TrustUIConfig() : DefaultWebUIConfig(content::kChromeUIScheme, kWebUIHost) {}

  bool IsWebUIEnabled(content::BrowserContext* context) override {
    return IsEligibleProfile(Profile::FromBrowserContext(context));
  }
};

}  // namespace rumium

#endif  // CHROME_BROWSER_UI_WEBUI_RUMIUM_UI_H_
