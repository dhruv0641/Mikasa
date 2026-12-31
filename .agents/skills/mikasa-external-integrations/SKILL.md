---
name: mikasa-external-integrations
description: "Connect MIKASA to a provider, extension, messaging or file API"
---

# Connect MIKASA to a provider, extension, messaging or file API

Start with reference/kit/MIKASA.md §09,11,15, rights record and fake endpoint.

1. Verify publisher, version, retention, PKCE scopes, quota, price and allowed destination. Minimize public fields and recheck redirects.
2. Use mocks first. Bound bytes and deadlines, honor Retry-After and open the circuit after repeated failures. Restrict retries to safe reads.
3. Test 429, malicious content, duplicate callback, revoked scope and timeout after dispatch. Confirm no secrets leave the adapter.

Return connector, mock evidence and disabled cases.

**On failure**

Mark uncertain sends UNKNOWN. Keep personal WhatsApp draft-only with user send.
