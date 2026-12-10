// Copyright 2026 The Rumium Authors
// Use of this source code is governed by a BSD-style license in the Rumium repository.

#ifndef CHROME_BROWSER_NET_RUMIUM_PROFILE_PREFS_H_
#define CHROME_BROWSER_NET_RUMIUM_PROFILE_PREFS_H_

#include <algorithm>
#include <optional>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

#include "base/values.h"
#include "chrome/browser/net/rumium_preset.h"
#include "chrome/browser/profiles/profile.h"
#include "components/prefs/pref_service.h"
#include "net/cert/rumium_settings.h"

namespace rumium {

inline constexpr char kSettingsPref[] = "rumium.trust_settings";

inline bool IsEligibleProfile(const Profile* profile) {
  return profile->IsRegularProfile() && !profile->IsOffTheRecord();
}

inline base::DictValue GetSettings(Profile* profile) {
  if (const auto* pref = profile->GetPrefs()->FindPreference(kSettingsPref)) {
    if (auto valid = ValidateSettings(pref->GetValue()->GetDict())) {
      return std::move(*valid);
    }
  }
  base::DictValue defaults;
  defaults.Set("version", 1);
  defaults.Set("developer_preset_enabled", false);
  defaults.Set("custom_hosts", base::ListValue());
  return defaults;
}

inline std::vector<std::string> GetTrustHosts(Profile* profile) {
  std::vector<std::string> hosts;
  if (!IsEligibleProfile(profile)) {
    return hosts;
  }
  auto settings = GetSettings(profile);
  for (const auto& host : *settings.FindList("custom_hosts")) {
    hosts.push_back(host.GetString());
  }
  if (settings.FindBool("developer_preset_enabled").value_or(false)) {
    for (std::string_view host : kPresetHosts) {
      hosts.emplace_back(host);
    }
  }
  return hosts;
}

}  // namespace rumium

#endif  // CHROME_BROWSER_NET_RUMIUM_PROFILE_PREFS_H_
