// Copyright 2026 The Rumium Authors
#pragma once

#import <Security/Security.h>
#import <Foundation/Foundation.h>
#include "base/apple/scoped_cftyperef.h"
#include "ios/web/security/rumium_root.h"
#include "net/cert/x509_certificate.h"

namespace rumium {
// Run on the verification worker. Keep WebKit's policies and add an explicit
// SSL hostname policy. Never modify the trust object used by the default path.
inline bool VerifyRoot(SecTrustRef original, NSString* host) {
  using base::apple::ScopedCFTypeRef;
  auto certificate = net::X509Certificate::CreateFromBytes(kRootDer);
  const auto now = base::Time::Now();
  if (!certificate || now < certificate->valid_start() || now > certificate->valid_expiry())
    return false;
  ScopedCFTypeRef<CFArrayRef> chain(SecTrustCopyCertificateChain(original));
  ScopedCFTypeRef<CFArrayRef> policies;
  if (!chain || SecTrustCopyPolicies(original, policies.InitializeInto()) != errSecSuccess ||
      !policies) return false;
  ScopedCFTypeRef<SecPolicyRef> ssl(SecPolicyCreateSSL(true, (__bridge CFStringRef)host));
  if (!ssl) return false;
  NSMutableArray* all = [(__bridge NSArray*)policies.get() mutableCopy];
  [all addObject:(__bridge id)ssl.get()];
  NSData* bytes = [NSData dataWithBytes:kRootDer.data() length:kRootDer.size()];
  ScopedCFTypeRef<SecCertificateRef> root(
      SecCertificateCreateWithData(nullptr, (__bridge CFDataRef)bytes));
  ScopedCFTypeRef<SecTrustRef> trust;
  if (!root || SecTrustCreateWithCertificates(chain.get(), (__bridge CFArrayRef)all,
                                               trust.InitializeInto()) != errSecSuccess)
    return false;
  NSArray* anchors = @[ (__bridge id)root.get() ];
  return SecTrustSetAnchorCertificates(trust.get(), (__bridge CFArrayRef)anchors) == errSecSuccess &&
         SecTrustSetAnchorCertificatesOnly(trust.get(), true) == errSecSuccess &&
         SecTrustEvaluateWithError(trust.get(), nullptr);
}
}  // namespace rumium
