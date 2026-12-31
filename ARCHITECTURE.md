# Proposed architecture

[Deployment](reference/kit/deploy.svg) · [Dependencies](reference/kit/modules.svg) · [Grounding](reference/kit/flow.svg) · [Office draft](reference/kit/sequence.svg) · [Learning](reference/kit/learn.svg)

The Dell hosts one private Python modular monolith with FastAPI and strict Pydantic interfaces. The domain depends on typed ports. Adapters depend inward. Run privileged device execution, one shared inference process and interruptible learning separately. No executor imports in learning, no experimental training imports in production. Use native Kotlin and a standard-user Windows helper. OCI may own public jobs only. See §18 for future directory boundaries.

A paired gateway authenticates, enforces scope and admits a typed request with digest, first event and outbox atomically. Duplicate keys with changed digest conflict. Validate acyclic plans of up to eight steps by default. Lease and fence workers. Policy binds action and target before the resource owner rechecks live state. Read back independently. Persist receipts before notifying. Never replay uncertain writes. Use one UI writer per device, one writer per document, two network reads and one GPU generation initially. Emergency stop outranks voice and alarms, then interactive, scheduled, evaluation and learning work.

Use encrypted SQLite with a single owner per host, rights checks on every read and write, deletion ledger and tested restore. Check WAL fixes before enabling WAL. Begin with lexical retrieval. Keep private indexes local. Nightly learning stages candidates one at a time. Daily evaluation uses a restricted view. Manual activation and rollback apply to workflows, weights and prompts.

## Contract starting points

[OpenAPI](reference/kit/contracts/openapi.yaml), [event envelope](reference/kit/contracts/event.schema.json) and [SQL](reference/kit/contracts/schema.sql) are immutable prototypes. Do not use them as production authorization. The API subset excludes proposed SSE and feedback endpoints. The insert trigger alone cannot enforce rights after revocation. The ledger check alone cannot impose owner approval or a ₹500 ceiling. Submit versioned proposals and consumer tests before implementation.
