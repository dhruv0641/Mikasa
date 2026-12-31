---
name: mikasa-memory-rag
description: "Change personal memory, SQLite retrieval, correction or deletion"
---

# Change personal memory, SQLite retrieval, correction or deletion

Start with reference/kit/MIKASA.md §08,12, source grants and synthetic corpus.

1. Check read and write rights, expiry and tombstones before ranking. Keep FTS and vectors inside the encrypted boundary.
2. Compare exact aliases and FTS5 BM25 against Gujarati marks. Add embeddings only for measured misses. Deduplicate and cite up to four records.
3. Measure recall@5 and zero forbidden retrieval. Correct, revoke, restore and verify summaries, caches and vectors remain clean.

Return migration or ranking change and deletion evidence.

**On failure**

Block reads first, flag offline replicas and quarantine affected adapters.
