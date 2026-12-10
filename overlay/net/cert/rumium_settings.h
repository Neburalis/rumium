// Copyright 2026 The Rumium Authors
#pragma once

#include <algorithm>
#include <optional>
#include <utility>
#include <vector>
#include "base/values.h"
#include "net/cert/rumium_host.h"

namespace rumium {
inline std::optional<base::DictValue> ValidateSettings(
    const base::DictValue& input) {
  const auto version = input.FindInt("version");
  const auto preset = input.FindBool("developer_preset_enabled");
  const auto* custom = input.FindList("custom_hosts");
  if (input.size() != 3 || version != 1 || !preset || !custom ||
      custom->size() > kMaxCustomHosts) {
    return std::nullopt;
  }
  std::vector<std::string> hosts;
  for (const auto& value : *custom) {
    if (!value.is_string()) {
      return std::nullopt;
    }
    auto host = NormalizeHost(value.GetString());
    if (!host) {
      return std::nullopt;
    }
    hosts.push_back(std::move(*host));
  }
  std::ranges::sort(hosts);
  hosts.erase(std::unique(hosts.begin(), hosts.end()), hosts.end());

  base::ListValue list;
  for (auto& host : hosts) {
    list.Append(std::move(host));
  }
  base::DictValue result;
  result.Set("version", 1);
  result.Set("developer_preset_enabled", *preset);
  result.Set("custom_hosts", std::move(list));
  return result;
}

}  // namespace rumium
