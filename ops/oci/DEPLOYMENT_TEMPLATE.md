# Oracle Always Free Deployment Template (M4 · Mumbai · NOT PROVISIONED)

> **Status:** Reference template only. Zero cloud resources created, zero keys embedded, zero paid services enabled (`₹0/month` default, hard ceiling `50,000` paise / `₹500/month`).
> Complete every check in [PRECHECK.md](PRECHECK.md) before running any provisioning step.

## Scope & Strict Privacy Boundary

- Allowed workload on OCI: **public-source scheduled jobs and anonymous job IDs only**.
- Forbidden on OCI: personal memory, SQLite user DBs, raw audio, raw screenshots, contacts, cookies, DOM dumps, embeddings, provider API keys, public dashboards, public inference endpoints.

## Minimum Network / Firewall Policy (Ingress & Egress)

| Direction | Rule | Value |
|---|---|---|
| Ingress | Public HTTP / HTTPS / DB / Inference / Dashboard | **DENY ALL** |
| Ingress | SSH (`22/tcp`) | Key-only over private tailnet/VPN CIDR only; disable password auth and root login |
| Ingress | Control plane / metrics | Bind `127.0.0.1` only (reachable solely via authenticated private tunnel) |
| Egress | Allowed | Explicit HTTPS (`443/tcp`) allowlist to approved public sources + OS security updates |
| Egress | Blocked | Metadata SSRF from worker (`169.254.169.254`), arbitrary LAN/RFC1918, paid API endpoints |

## Hardened `systemd` Unit Template (Public Worker Only)

Save on the authorized host as `/etc/systemd/system/mikasa-public-worker.service` (not installed automatically):

```ini
[Unit]
Description=MIKASA Public-Source Worker (Zero-Cost / No Personal Data)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=mikasa
Group=mikasa
WorkingDirectory=/opt/mikasa
Environment=PYTHONUNBUFFERED=1
Environment=MIKASA_MODE=oci_public_only
Environment=MIKASA_MONTHLY_BUDGET_PAISE=0
Environment=MIKASA_ALLOW_PAID_ROUTES=false
ExecStart=/opt/mikasa/.venv/bin/python -B -m brain.cli health
Restart=on-failure
RestartSec=10

# Sandboxing & least privilege
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/var/lib/mikasa-public
CapabilityBoundingSet=
AmbientCapabilities=
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
SystemCallFilter=@system-service
MemoryMax=2G
CPUQuota=100%

[Install]
WantedBy=multi-user.target
```

## SSH Hardening Checklist (`/etc/ssh/sshd_config.d/99-mikasa.conf`)

```text
PermitRootLogin no
PasswordAuthentication no
KbdInteractiveAuthentication no
PubkeyAuthentication yes
AllowUsers mikasa-ops
X11Forwarding no
AllowTcpForwarding local
```

## Rollback & Tear-Down Verification

1. Before updates: snapshot public worker state locally and verify SHA-256 manifest.
2. On failed health check or unexpected billing alert (`50%` / `80%` / `95%`):
   - `sudo systemctl stop mikasa-public-worker`
   - Revoke device/tunnel keys in local pairing store.
   - Verify Oracle Cloud Console cost meter remains `₹0.00` (Always Free).
