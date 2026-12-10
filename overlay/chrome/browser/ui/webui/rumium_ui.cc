// Copyright 2026 The Rumium Authors
// Use of this source code is governed by a BSD-style license in the Rumium repository.

#include "chrome/browser/ui/webui/rumium_ui.h"

namespace rumium {

void TrustMessageHandler::RegisterMessages() {
  web_ui()->RegisterMessageCallback(
      "rumiumGet",
      base::BindRepeating(&TrustMessageHandler::Get, base::Unretained(this)));
  web_ui()->RegisterMessageCallback(
      "rumiumPreview", base::BindRepeating(&TrustMessageHandler::Validate,
                                           base::Unretained(this), false));
  web_ui()->RegisterMessageCallback(
      "rumiumApply", base::BindRepeating(&TrustMessageHandler::Validate,
                                         base::Unretained(this), true));
}

bool TrustUIConfig::IsWebUIEnabled(content::BrowserContext* context) {
  return IsEligibleProfile(Profile::FromBrowserContext(context));
}

}  // namespace rumium
