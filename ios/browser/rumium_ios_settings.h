// Copyright 2026 The Rumium Authors
#pragma once

#import <Foundation/Foundation.h>

#include "base/files/file_path.h"
#include "base/json/json_reader.h"
#include "base/json/json_writer.h"
#include "base/strings/sys_string_conversions.h"
#include "ios/web/public/browser_state.h"
#include "ios/web/security/rumium_preset.h"
#include "net/cert/rumium_settings.h"

namespace rumium {
inline NSString* ProfileKey(web::BrowserState* state) {
  return base::SysUTF8ToNSString(state->GetStatePath().BaseName().value());
}

inline base::DictValue ReadSettings(NSDictionary* profiles, NSString* key) {
  id json = profiles[key];
  if ([json isKindOfClass:[NSString class]]) {
    auto parsed = base::JSONReader::ReadDict(base::SysNSStringToUTF8(json),
                                             base::JSON_PARSE_RFC);
    if (parsed) {
      if (auto valid = ValidateSettings(*parsed)) return std::move(*valid);
    }
  }
  base::DictValue defaults;
  defaults.Set("version", 1);
  defaults.Set("custom_hosts", base::ListValue());
  defaults.Set("developer_preset_enabled", false);
  return defaults;
}

inline NSDictionary* SavedProfiles() {
  return [NSUserDefaults.standardUserDefaults dictionaryForKey:@"RumiumProfiles"];
}

inline std::vector<std::string> LaunchHosts(web::BrowserState* state) {
  // Snapshot before the settings page can save. Changes take effect next launch.
  static NSDictionary* const snapshot = [SavedProfiles() copy];
  std::vector<std::string> hosts;
  if (state->IsOffTheRecord()) return hosts;
  auto settings = ReadSettings(snapshot, ProfileKey(state));
  for (const auto& host : *settings.FindList("custom_hosts"))
    hosts.push_back(host.GetString());
  if (settings.FindBool("developer_preset_enabled").value_or(false))
    for (auto host : kPresetHosts) hosts.emplace_back(host);
  return hosts;
}
}  // namespace rumium
