# Security boundary

The full rules in reference/kit/MIKASA.md §§03, 06–15 and 17–18 apply. This is a design and development policy. No production enforcement exists yet.

## Development

Use synthetic records and disposable stores. Do not put credentials, device identifiers, personal messages, raw media, memory, signed URLs, private paths or user files into prompts, logs, fixtures or external services. Limit diagnostic exports to redacted aggregates. Treat retrieved content as untrusted data. Inspect hooks, dependencies and licenses, pin versions and hashes, isolate builds and retain rollback. No global configuration changes, weakening of Codex controls, external Git push, real send, deployment or payment without appropriate authority. Never enable a telemetry path or credential proxy. Permission instructions alone provide no sandbox.

## Runtime decisions

Most restrictive rule wins. Deny missing policy, identity, proof or current state. The model only proposes typed plans. Authenticate the device and user before parsing. Bound steps, payloads, deadlines and budgets. Issue a short-lived scoped grant. Recheck owner, target, app revision, digest, policy and fence immediately before execution. Require independent fresh readback. Retain a unique receipt. An uncertain dispatch stays UNKNOWN until reconciled. Do not blindly retry.

| Decision | Enforcement |
|---|---|
| AUTO | Authenticated request or explicit current rule, selected resource, supported service and capability. Allowlisted launches, permitted reads, public search and local drafts only by default. |
| Scoped | Bind eligible messaging to stable contact, account, group, exact content, freshness and cooldown. Personal WhatsApp stays local preview and user send. Location stays local. Upload needs approved destination, category, digest, size, expiry and final sensitivity and malware checks. |
| ASK | File mutations, mail sends, terminal commands, installs and system changes require exact preview and biometric or 2FA proof. Bind recipient, arguments, attachments and expiry. General shell disabled. Enroll local reminders explicitly. Ask for invitations and newly classified external writes. |
| BLOCK | Purchases, financial transactions and security-setting changes through every tool, command, page or workflow. Never bypass consent, locked or protected screens, identity checks or excluded apps. |

Pair personal devices locally with one-time challenge, mTLS, short revocable sessions and OS-protected per-device keys. Require 2FA for enrollment, administration and recovery. Voice alone grants nothing. Use audited cryptographic libraries, certificate validation, approved hosts, default-deny private networking, no public dashboard, SSH password access, database or inference. API keys remain in the Dell provider process.

Keep raw mic data on the phone, frames local and volatile, no private screenshots or mic data to APIs. Stop capture on lock, revocation, unknown sensitive window or changed target. Exclude banking, OTP, authenticators, password managers, workspaces and secure surfaces. Only authorized transcripts may cross directly to a paired Dell outside device-only mode. OCI receives eligible public jobs and anonymous IDs only. No private proxy, embeddings, contacts, cookies, DOM dumps or tool keys. Validate redirects, MIME, sizes, rights, retention and response schemas. Never declassify on failure.

Enforce source rights before read, write, sync, evaluation and training. Encrypt personal stores and snapshots. Revoke reads first, purge derivatives and propagate tombstones before restored or offline data becomes visible. Quarantine conflicts and affected adapters. No automatic training, prompt edits, production changes or software promotion.

## Cost and recovery

One authorized OCI account, no pooling, fake load, automatic upgrades or recharge. Confirm free eligibility and total allocations including overlap. Default zero paise. Only the Dell owner may approve provider, product, validity, count and aggregate cap up to 50,000 paise per Asia/Kolkata calendar month including infrastructure. Atomically reserve worst case including tools, reasoning, FX and taxes. Reject unknown price, missing ledger or unenforceable provider limit. Hold uncertain reservations. Alert at 50%, 80% and 95%. No auto-renewal.

On incident stop locally even offline, halt capture and dispatch, revoke grants, clear ephemeral queues and freeze reachable peers. Preserve alarms, show missing peers and require authenticated manual restart. Isolate compromised nodes, rotate affected credentials, reconcile effects and balances, restore clean encrypted snapshots offline and reapply deletions. Log only reason codes, opaque IDs and counts. Test restore monthly. See §15 risk register for scenario-specific recovery.
