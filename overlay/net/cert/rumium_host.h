// Copyright 2026 The Rumium Authors
// Use of this source code is governed by a BSD-style license in the Rumium repository.

#ifndef NET_CERT_RUMIUM_HOST_H_
#define NET_CERT_RUMIUM_HOST_H_

#include <algorithm>
#include <array>
#include <cstdint>
#include <optional>
#include <span>
#include <string>
#include <string_view>

namespace rumium {

inline constexpr size_t kMaxCustomHosts = 256;
inline constexpr size_t kMaxSettingsBytes = 128 * 1024;

// ASCII DNS names only. Internationalized names must already be in Punycode.
// Requiring a letter at the start of the last label also excludes IP literals
// and legacy IPv4 number forms, including decimal, octal and hex.
inline std::optional<std::string> NormalizeHost(std::string_view input) {
  if (input.empty() || input.size() > 253 ||
      input.find('.') == std::string_view::npos) {
    return std::nullopt;
  }
  std::string host(input);
  for (char& c : host) {
    if (c >= 'A' && c <= 'Z') {
      c += 'a' - 'A';
    }
  }
  for (std::string_view remaining(host);;) {
    const size_t dot = remaining.find('.');
    const auto label = remaining.substr(0, dot);
    if (label.empty() || label.size() > 63 || label.front() == '-' ||
        label.back() == '-' || !std::ranges::all_of(label, [](char c) {
          return (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '-';
        })) {
      return std::nullopt;
    }
    if (dot == std::string_view::npos) {
      if (label.front() < 'a' || label.front() > 'z') {
        return std::nullopt;
      }
      return host;
    }
    remaining.remove_prefix(dot + 1);
  }
}

inline bool PermitsHost(std::span<const std::string> hosts,
                        std::string_view name) {
  if (hosts.empty()) {
    return false;
  }
  const auto host = NormalizeHost(name);
  return host && std::ranges::find(hosts, *host) != hosts.end();
}

// Both HTTP/2 and HTTP/3 use this guard via SpdySession::CanPool.
inline bool CanReuseSession(std::string_view original_host,
                            std::string_view new_host,
                            std::span<const std::array<uint8_t, 32>> chain,
                            const std::array<uint8_t, 32>& root_spki) {
  return original_host == new_host ||
         std::ranges::find(chain, root_spki) == chain.end();
}

}  // namespace rumium

#endif  // NET_CERT_RUMIUM_HOST_H_
