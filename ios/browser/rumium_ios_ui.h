// Copyright 2026 The Rumium Authors
#pragma once

#include "base/functional/bind.h"
#include "url/gurl.h"
#include "base/memory/ref_counted_memory.h"
#include "ios/web/public/web_state.h"
#include "ios/web/public/webui/url_data_source_ios.h"
#include "ios/web/public/webui/web_ui_ios.h"
#include "ios/web/public/webui/web_ui_ios_controller.h"
#include "ios/web/security/rumium_ios_settings.h"
#include "ios/chrome/browser/webui/ui_bundled/rumium_resources.h"

namespace rumium {
class Assets final : public web::URLDataSourceIOS {
 public:
  std::string GetSource() const override { return "rumium"; }
  std::string GetMimeType(std::string_view path) const override {
    if (path == "trust.js") return "application/javascript";
    if (path == "trust.css") return "text/css";
    return "text/html";
  }
  void StartDataRequest(std::string_view path, GotDataCallback reply) override {
    std::string_view data;
    if (path.empty() || path == "index.html") data = kTrustHtml;
    else if (path == "trust.js") data = kTrustJs;
    else if (path == "trust.css") data = kTrustCss;
    if (data.empty()) { std::move(reply).Run(nullptr); return; }
    std::move(reply).Run(base::MakeRefCounted<base::RefCountedStaticMemory>(
        base::as_byte_span(data)));
  }
};

class TrustUI final : public web::WebUIIOSController {
 public:
  TrustUI(web::WebUIIOS* ui, const std::string& host) : WebUIIOSController(ui, host) {
    auto* state = ui->GetWebState()->GetBrowserState();
    web::URLDataSourceIOS::Add(state, new Assets());
    LaunchHosts(state);
    if (state->IsOffTheRecord()) return;
    for (const char* name : {"rumiumGet", "rumiumPreview", "rumiumApply"})
      ui->RegisterMessageCallback(name, base::BindRepeating(&TrustUI::Handle,
                                  base::Unretained(this), std::string(name)));
  }

  bool OverrideHandleWebUIIOSMessage(const GURL& source_url, std::string_view) override {
    return source_url.DeprecatedGetOriginAsURL() != GURL("chrome://rumium/");
  }

 private:
  void Handle(std::string name, const base::ListValue& args) {
    auto* tab = web_ui()->GetWebState();
    auto* state = tab->GetBrowserState();
    if (state->IsOffTheRecord() || tab->GetLastCommittedURL().DeprecatedGetOriginAsURL() !=
        GURL("chrome://rumium/") || args.empty() || !args[0].is_string()) return;
    NSString* key = ProfileKey(state);
    if (name == "rumiumGet") {
      base::DictValue result;
      base::ListValue hosts;
      for (auto h : kPresetHosts) hosts.Append(h);
      result.Set("preset_hosts", std::move(hosts));
      result.Set("settings", ReadSettings(SavedProfiles(), key));
      result.Set("root_fingerprint", kRootFingerprint);
      web_ui()->ResolveJavascriptCallback(args[0], result);
      return;
    }
    if (args.size() == 2 && args[1].is_string() && args[1].GetString().size() <= kMaxSettingsBytes) {
      auto parsed = base::JSONReader::ReadDict(args[1].GetString(), base::JSON_PARSE_RFC);
      auto valid = parsed ? ValidateSettings(*parsed) : std::nullopt;
      if (valid) {
        if (name == "rumiumApply") {
          auto json = base::WriteJson(*valid);
          if (!json) { web_ui()->RejectJavascriptCallback(args[0], "Ошибка записи"); return; }
          NSMutableDictionary* profiles = [SavedProfiles() mutableCopy] ?: [NSMutableDictionary dictionary];
          profiles[key] = base::SysUTF8ToNSString(*json);
          [NSUserDefaults.standardUserDefaults setObject:profiles forKey:@"RumiumProfiles"];
        }
        web_ui()->ResolveJavascriptCallback(args[0], *valid);
        return;
      }
    }
    web_ui()->RejectJavascriptCallback(args[0], "Проверьте формат Rumium v1 и точные DNS-имена.");
  }
};
}  // namespace rumium
