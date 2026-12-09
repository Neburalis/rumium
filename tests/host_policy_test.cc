// Copyright 2026 The Rumium Authors. SPDX-License-Identifier: BSD-3-Clause
#include "net/cert/rumium_host.h"

#include <cstdlib>
#include <iostream>

namespace {
void Expect(bool condition, std::string_view description) {
  if (!condition) {
    std::cerr << "FAILED: " << description << '\n';
    std::exit(1);
  }
}
}  // namespace

int main() {
  const std::array<std::string, 2> allowed{"sberbank.ru", "xn--e1afmkfd.xn--p1ai"};
  Expect(!rumium::PermitsHost({}, "sberbank.ru"), "empty list trusts nothing");
  Expect(rumium::PermitsHost(allowed, "SBERBANK.RU"), "DNS case folding");
  Expect(rumium::PermitsHost(allowed, "xn--e1afmkfd.xn--p1ai"), "ASCII IDN");
  for (const auto host : {"www.sberbank.ru", "evil-sberbank.ru", "sberbank.ru.evil.ru",
                          "evil.ru", "sberbank.ru.", "127.0.0.1"}) {
    Expect(!rumium::PermitsHost(allowed, host), host);
  }
  for (const auto host : {"*.sberbank.ru", "https://sberbank.ru", "sberbank.ru/",
                          "sberbank.ru:443", "[::1]", "127.0.0.1", "0x7f.0x1",
                          "1.01", "example..ru", ".example.ru", "-example.ru", "example-.ru",
                          "example .ru", "example_ru", "пример.рф", "ru", "", "sberbank.ru."}) {
    Expect(!rumium::NormalizeHost(host), host);
  }
  Expect(!rumium::NormalizeHost(std::string_view("valid.ru\0evil.ru", 16)), "embedded NUL");
  Expect(!rumium::NormalizeHost(std::string(64, 'a') + ".ru"), "label too long");
  Expect(rumium::NormalizeHost(std::string(63, 'a') + ".ru").has_value(), "63-character label");

  constexpr std::array<uint8_t, 32> rumium_root{11};
  constexpr std::array<uint8_t, 32> ordinary_root{22};
  constexpr std::array<uint8_t, 32> leaf{33};
  const std::array rumium_chain{leaf, rumium_root};
  const std::array ordinary_chain{leaf, ordinary_root};
  Expect(rumium::CanReuseSession("a.ru", "a.ru", rumium_chain, rumium_root), "same host works");
  Expect(!rumium::CanReuseSession("a.ru", "b.ru", rumium_chain, rumium_root), "cross-host coalescing is refused");
  Expect(rumium::CanReuseSession("a.ru", "b.ru", ordinary_chain, rumium_root), "ordinary chains use Chromium rules");
}
