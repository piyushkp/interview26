# Designing Dropbox (File Storage and Multi-Device Sync)

> Users drop files into a folder on one device, and the files show up on their other devices and for the people they share with. The file can be a 2 KB note or a 50 GB video, and the network can be a flaky phone connection. The central idea is to **split the bytes from the metadata**. Files are cut into **4 MB content-addressed blocks** that clients upload **directly to blob storage** through presigned URLs. A file is then just a **list of block hashes**, committed to a **per-namespace append-only journal** with a compare-and-swap on the parent revision. Every device syncs by asking "what changed since my cursor?", and a thin push nudge tells it when to ask. The hard parts are **large files over flaky networks**, **making N devices converge quickly without ever losing an edit**, and **never losing a byte at exabyte scale for a price that works**. All numbers below are assumptions.

**Framework map:** Requirements (1) → Estimates that decide something (2) → Entities and API (3) → High-level design, one endpoint at a time (4) → Deep dives driven by the non-functional requirements (5) → Staff+ deep dives (6) → Bottlenecks and failures (7) → Delivery appendix.

---

## 1. Clarify the Requirements

**Clarifying questions I'd ask first** (assumed answers in brackets):
- Which clients? [Desktop sync clients (macOS, Windows, Linux), mobile apps and the web. The desktop client is the hard one, because it syncs automatically in the background.]
- Maximum file size? [50 GB per file. Typical files are small: the median is ~100 KB, the mean ~2 MB.]
- What happens when two devices edit the same file offline? [Never lose either edit. Keep both, as a "conflicted copy". No automatic merging of binary files.]
- Sharing: whole folders or single files? Live collaboration? [Folders shared with read or edit roles, plus read-only links. No real-time co-editing; that's a Google Docs problem.]
- Version history? [Yes, 30 days, so deleted or overwritten files can be restored. It matters for ransomware (6.1).]
- Global? [Yes. Each user's or team's metadata is homed in one region.]

### Functional requirements (top 3)
1. **Users should be able to upload and download files of any size up to 50 GB** from any device. Interrupted transfers resume where they stopped.
2. **Users' devices should sync automatically.** A change made on one device (create, edit, rename, move, delete) appears on the user's other online devices within seconds. Offline devices catch up when they reconnect, and concurrent edits never silently overwrite each other.
3. **Users should be able to share a folder** with other users (viewer or editor) **or a file through a link**. Shared folders sync to every member's devices like their own files.

**Reads vs. writes:** uploading and committing a change are synchronous writes (the user sees a check mark when it's durable). Fanning that change out to other devices is asynchronous: a push nudge, then a synchronous pull of the delta. Downloads and browsing are synchronous reads. Thumbnails, search indexing, malware scanning and garbage collection are asynchronous background work.

**Invariants that must never break**
- **An acknowledged file is never lost**, and it reads back bit-for-bit (the block hash proves it).
- **No silent lost update.** If two devices edit the same version of a file, both edits survive.
- **Every device converges** to the same tree for a namespace, in the same order of changes, with no change skipped.
- **No access without permission.** A user can never read a block that isn't in a namespace they can see.

**Pinned-down semantics**
- **"Synced"** means: the change is in the namespace journal, and every online device subscribed to that namespace has applied it.
- **Freshness:** "within seconds" means p99 < 5 s for a ≤ 1 MB change between two online devices on decent networks. Big files are bounded by bandwidth, not by us.
- **Order:** changes are totally ordered **within a namespace** (a user's root folder or one shared folder). There's no order across namespaces, and no product need for one.
- **A silent source:** if a device goes offline mid-upload, nothing is committed. Its blocks sit unreferenced until it returns (resume) or garbage collection reclaims them. Other devices never see a half-uploaded file.
- **The user's latency budget:** the desktop client works offline-first, so saving a file is always instant locally. The budget that matters is "spinner until the green check": < 1 s after the bytes are uploaded.

### Non-functional requirements

| Requirement | Target |
|---|---|
| **Durability** | Acked files: 99.999999999% (11 nines) a year. Committed metadata: RPO 0 within a region. |
| **Consistency** | Per namespace, commits are linearizable (one total order, CAS on parent revision). Read-your-writes on the committing device. Other devices converge p99 < 5 s. |
| **Latency** | Commit p99 < 300 ms server-side. Small-change propagation p99 < 5 s device-to-device. Browse/list p99 < 200 ms. Transfers reach ≥ 80% of the client's link bandwidth. |
| **Scale** | 500M registered users, 100M DAU, ~50M concurrent connected devices, ~7K commits/s peak, ~1 EB stored |
| **Availability** | Downloads and browsing 99.99%. Commits 99.95% per region. The client keeps working offline when we don't. |
| **Security** | TLS in transit, encryption at rest, ACL per namespace, short-lived scoped block URLs, no dedup side channel, tenant isolation for teams |
| **Cost** | ≤ $10 per TB-month of stored data all-in, which works out to ≲ $80 per 1,000 DAU a month. Cost should scale with bytes stored, not with request count. |

### Scope
- **In scope:** chunked, resumable upload and download; the metadata journal and sync protocol; conflict handling; folder sharing and links; push notifications to devices; block dedup and garbage collection; version history; durability and cost of the block store.
- **Out of scope:** real-time co-editing, full-text search, previews and thumbnails (async consumers of the change log), billing, and the desktop client's file-system internals beyond what the protocol needs.
- **The requirements that shape the architecture most:** (1) 50 GB files over flaky networks force chunking and direct-to-blob transfer; (2) convergence without lost edits forces an ordered per-namespace journal with CAS commits; (3) exabyte durability at a target cost forces content-addressed, erasure-coded block storage with tiering.
- **Scoping statement:** "I'll design the **upload-and-commit path** first, because it fixes the data model everything else depends on: blocks and a journal. Then sync (the journal read side and notifications), then sharing, which turns out to be cheap once the namespace model exists. Cost and durability of the block store come in the deep dives."

---

## 2. Estimation & Scale (only numbers that decide something)

I'll skip exhaustive math and compute only what changes a decision.

| Quantity | Assumption | Result | Decision it drives |
|---|---|---|---|
| Commits (file changes) | 100M DAU × 2 changed files/day | 200M/day ≈ **2.3K/s avg, ~7K/s peak** (3×) | Comfortably sharded SQL. No exotic write store. |
| Upload bytes | 200M × ~2 MB avg (after block dedup) | ~400 TB/day ≈ **37 Gbps avg, ~110 Gbps peak** | **Bytes must never pass through app servers.** Presigned direct-to-blob. |
| Download bytes | Each change reaches ~3 other devices or members | ~1.2 PB/day ≈ **110 Gbps avg, ~330 Gbps peak** | Egress is a top cost line. Send only changed blocks; CDN for public links. |
| Stored data | 500M users × ~2 GB average logical | **~1 EB logical**, ~0.8 EB after within-account dedup and compression | Storage cost dominates COGS. Erasure coding (1.5×) instead of 3× replication; tiering. |
| Blocks | 0.8 EB ÷ ~4 MB average block | **~200B blocks** | The block index is its own sharded KV store, not a column on files. |
| File metadata | 500M users × ~1,000 files × ~300 B, plus revisions and indexes | **~200–300 TB** | Far beyond one host (a few TB each): **~256 shards keyed by namespace**. |
| Concurrent devices | 100M DAU × ~1.5 devices, ~1/3 online at peak | **~50M open connections** | Polling every 30 s would be ~1.7M QPS of mostly empty answers, so we need **long-poll/WebSocket nudges**. At ~500K connections per box: ~100 notification servers. |
| Largest file | 50 GB ÷ 4 MB | **12,500 blocks**, a ~400 KB block list | Per-block retry and resume; a commit request can carry the whole list. |

**Read vs. write:** metadata is read-heavy (~10 list/browse/changes calls per commit). Bytes are ~3:1 download to upload. Unlike a social feed, though, **every write must be durable before it's acked** and every write fans out to a known small set of devices. It's a balanced, durability-first workload, not a cache-everything one.

**Skew that averages hide**
- **Hot namespaces:** a company-wide shared folder with 50K members. One commit there means 50K devices asking for the same delta. That's a thundering herd on one shard (5.4).
- **Bursty clients:** a user unzipping 100K files, or a first-time sync of a 2 TB folder, produces long commit and upload bursts from one account (rate-limited per account and batched; 7.1).
- **Big files are rare but dominate bytes:** < 1% of files make up most stored bytes, so bandwidth and storage cost are about large files, while QPS is about small ones.

---

## 3. Core Entities & APIs

### 3.1 Core entities (first draft)
- **User** and **Device**: the actor and each installed client.
- **Namespace**: a root of a file tree with its own ordered history. Every user has a root namespace; each shared folder is its own namespace.
- **Mount**: where a namespace appears in a user's tree, with their role (owner, editor, viewer).
- **File (entry)**: a path in a namespace pointing to a revision.
- **Revision**: an immutable version of a file, i.e. a size plus an ordered **block list**.
- **Block**: a ≤ 4 MB chunk of content, identified by its SHA-256 hash.
- **Journal entry**: one change in a namespace's ordered history, numbered by a journal ID (`jid`).
- **Cursor**: a device's position in each namespace's journal.
- **Shared link**: a token granting read access to a file or folder.

### 3.2 APIs

REST over HTTPS for clients. Internal calls are gRPC. The user and device come from the OAuth token (`Authorization: Bearer …`), never from the body. Every mutating call takes an `Idempotency-Key`.

**FR1: upload and download (three steps for upload)**

```http
POST /v1/blocks/check
{ "namespace_id": "ns_42", "hashes": ["sha256:aa..", "sha256:bb..", "sha256:cc.."] }
-> 200 { "missing": [
          { "hash": "sha256:bb..", "put_url": "https://blk.example.com/...sig...", "expires_in": 900 } ] }
```
The server answers "missing" for any block **not already referenced by this namespace's dedup domain** (the owning user or team). It never reveals whether *someone else* has the block (5.3).

```http
PUT <put_url>            # straight to the block store, 4 MB body, Content-SHA256 header
-> 201                   # store verifies the hash; a re-PUT of the same hash is a no-op (idempotent)

POST /v1/files/commit
Idempotency-Key: dev_7:op_9812
{ "namespace_id": "ns_42", "path": "/Photos/trip.mov",
  "parent_rev": "rev_17",              // null for a new file
  "size": 8000000000, "block_hashes": ["sha256:aa..", "sha256:bb..", ...],
  "client_mtime": "2026-12-03T10:15:00Z" }
-> 200 { "file_id": "f_9", "rev": "rev_18", "jid": 88123 }
-> 409 { "error": "conflict", "current_rev": "rev_19" }    // someone else committed first
-> 412 { "error": "missing_blocks", "hashes": ["sha256:cc.."] }
-> 403 (no edit role)   507 (over quota)   429 (rate limited)
```
**A 200 means durable:** the journal entry is committed on the shard primary and a synchronous replica, and every block it references is in the block store. Retrying with the same key returns the original result.

```http
GET /v1/files/{file_id}/content?rev=rev_18
-> 200 { "size": 8000000000,
         "blocks": [ { "hash": "sha256:aa..", "get_url": "https://blk.example.com/...sig..." }, ... ] }
```
Block URLs are presigned, scoped to one block, and valid for 15 minutes. Large block lists are paginated.

**FR2: sync**

```http
GET /v1/changes?cursor=ns_42:88100,ns_77:5512&limit=2000
-> 200 { "entries": [ { "ns": "ns_42", "jid": 88123, "op": "upsert", "path": "/Photos/trip.mov",
                        "rev": "rev_18", "size": 8000000000 }, ... ],
         "cursor": "ns_42:88123,ns_77:5512", "has_more": false }
-> 410 { "error": "reset", "reason": "cursor_invalid" }    // the client must re-list (6.3)

GET /v1/changes/wait?cursor=...    (long poll, or a WebSocket subscription carrying the same message)
-> 200 { "changes": true }   or after ~60 s  { "changes": false, "backoff": 0 }
```
The cursor is a vector with one `jid` per mounted namespace. The server encodes and signs it, so the client treats it as opaque.

**FR3: share**

```http
POST /v1/shared-folders            { "path": "/Team Plans" }                 -> 201 { "namespace_id": "ns_77" }
POST /v1/shared-folders/ns_77/members { "email": "b@x.com", "role": "editor" } -> 202 (invite pending)
DELETE /v1/shared-folders/ns_77/members/{user_id}                              -> 204
POST /v1/shared-links  { "path": "/Team Plans/deck.pdf", "expires": "2026-12-31", "password": "..." }
-> 201 { "url": "https://db.example.com/s/Xy7k..." }
```
Only owners and editors can invite. Only owners can remove members or delete the folder.

---

## 4. High-Level Design

**No optional data-flow section:** this is a request-driven product, not a pipeline. The one long sequence (upload → commit → nudge → pull → download) is traced in 5.2.

### v1: the simplest thing that works

```mermaid
flowchart LR
    C["Client"] -- "upload whole file" --> APP["App server"]
    APP --> S3[("Object store<br/>one object per file")]
    APP --> DB[("Postgres<br/>files table")]
    C -- "poll every 30 s" --> APP
```

A client `POST`s the whole file to an app server, which writes it to S3 and a row to Postgres. Other devices poll "what changed?" every 30 seconds.

- **Pros:** tiny, obviously correct for small files, one database.
- **Cons, in order of pain:**
  1. **Bytes through app servers:** ~110 Gbps of peak uploads would need a fleet sized for bandwidth, not logic.
  2. **50 GB uploads aren't resumable.** A dropped connection at 49 GB restarts from zero.
  3. **Editing 1 byte re-uploads the whole file.** That wastes bandwidth and storage.
  4. **Polling:** 50M devices every 30 s is ~1.7M QPS, almost all of it returning "nothing changed", while freshness is still up to 30 s.
  5. **Last writer wins.** Two devices editing offline silently clobber each other.
  6. **One Postgres** can't hold ~250 TB of metadata.

### v2: built one endpoint at a time

Each fix maps to a flaw: blocks plus presigned URLs fix 1–3, the journal and cursor fix 4–5 (with nudges), and namespace sharding fixes 6.

```mermaid
flowchart TB
    subgraph Clients
        D["Desktop client<br/>watcher, hasher, local DB"]
        M["Mobile / Web"]
    end
    D & M -->|HTTPS| EDGE["Edge / L7 LB<br/>TLS, auth, rate limits"]
    EDGE --> META["Metadata API<br/>(stateless)"]
    EDGE --> NOTIF["Notification servers<br/>long-poll / WebSocket"]
    D & M -. "presigned PUT/GET (bytes)" .-> BLK["Block servers<br/>verify hash, encrypt"]
    BLK --> BS[("Block store<br/>erasure-coded, multi-AZ")]
    META --> BIDX[("Block index KV<br/>(domain, hash) → location")]
    META --> MDB[("Metadata DB<br/>sharded SQL by namespace_id<br/>journal, files, mounts")]
    META --> RC[("Redis<br/>mounts, journal tail")]
    MDB -- "CDC / outbox" --> K[["Kafka<br/>ns-changes"]]
    K --> NOTIF
    K --> ASYNC["Async workers<br/>thumbnails, search, scan, GC"]
    CDN["CDN (shared links)"] -.-> BLK
```

Solid arrows are synchronous request paths; dotted arrows carry file bytes, which never touch the Metadata API.

**FR1, upload, step by step**
1. **The client chunks and hashes.** The desktop watcher sees `/Photos/trip.mov` change, waits 500 ms for writes to settle, splits the file into 4 MB blocks and computes SHA-256 per block. It compares the hashes with its local DB of the last synced revision, so an edit to one region yields only the changed blocks.
2. **`POST /blocks/check`:** the Metadata API batch-reads the **block index** at `(dedup_domain, hash)` and returns presigned PUT URLs for missing blocks only. *No state changes.*
3. **`PUT` block × N, in parallel** (4–8 streams) straight to the **block servers**, which verify the hash of the bytes they received, encrypt, write to the block store and insert `(domain, hash) → location` into the block index. *A block is now durable but unreferenced.* A retry of the same hash is a no-op, so resuming is just "check again, upload what's still missing".
4. **`POST /files/commit`:** the Metadata API checks the user's role on the namespace (cached mounts), confirms every hash is in the block index (else `412`), then runs **one transaction on the namespace's shard**:
   - `UPDATE namespaces SET latest_jid = latest_jid + 1 WHERE ns_id = :ns RETURNING latest_jid`. This row lock is the per-namespace serialization point.
   - CAS on the file: `UPDATE files SET rev = :new WHERE ns_id = :ns AND path_key = :p AND rev = :parent_rev`. Zero rows means `409`.
   - `INSERT` the revision (block list) and the **journal entry** `(ns_id, jid)`, plus an outbox row and the idempotency record.
5. **Ack** `{rev, jid}` after the commit reaches the synchronous replica. The client marks the file green.

*Callout: the client needs a local DB of its last-synced state to do delta uploads; I'll treat it as given.*

**FR1, download:** `GET /files/{id}/content` checks access, reads the revision's block list and returns presigned GET URLs. The client fetches only blocks it doesn't already have locally (moved or copied files cost nothing) and assembles the file in a temp location, then atomically renames it into place.

**FR2, sync**
1. Every commit lands in the **outbox → Kafka `ns-changes`** (partitioned by `ns_id`, so order holds per namespace).
2. **Notification servers** hold one long-lived connection per device, subscribed to the device's namespaces. A consumer maps `ns_id` → connected devices (via a Redis subscription registry) and sends a **thin nudge**: "ns_42 changed, jid 88123". It carries no data, so a lost nudge costs freshness, not correctness.
3. The device calls **`GET /changes?cursor=…`**, which reads `journal WHERE ns_id = ? AND jid > ? ORDER BY jid LIMIT 2000` on each namespace's shard. It applies entries in order (downloading blocks as above) and stores the new cursor only after applying, so a crash replays rather than skips.
4. **Conflict:** if a local edit's commit returns `409`, the client downloads the winner and saves its own version as `trip (Device B's conflicted copy 2026-12-03).mov`, which is itself a normal commit. Nothing is lost and no merge logic is needed on the server.
5. **Backstop:** if a device hasn't been nudged for 10 minutes, it calls `/changes` anyway.

**FR3, share**
- **Sharing a folder** creates a new namespace, moves the folder's entries into it (the cross-shard move, 6.4) and inserts a **mount** for the owner. Inviting a member inserts their mount row and a journal entry in *their* root namespace saying "mount ns_77 at /Team Plans". Their devices then add `ns_77` to their cursor vector and sync it from `jid 0` like any other namespace. **No file data is copied, ever.**
- **Removing a member** deletes the mount (their devices drop the folder locally on the next sync) and evicts cached ACLs. Already-issued block URLs expire within 15 min.
- **Shared links:** a row `(token → ns_id, path, expiry, password_hash)`. Viewing the link resolves the path to its current revision and serves blocks through the CDN.

### 4.1 Clients
- **Desktop:** a sync engine with a file-system watcher, a local SQLite DB of the synced tree (path → rev, block hashes), an upload queue and a download queue. It's offline-first: local edits are queued and committed when connectivity returns.
- **Mobile and web:** on-demand clients that browse the metadata API and download on tap (camera upload is just FR1).
- **Protocols:** HTTPS/HTTP2 for API and block transfer, and one long-lived connection (WebSocket, or long-poll where proxies break WebSockets) for nudges. **DNS** geo-routes to the nearest edge. **CDN** only for shared-link content; private sync traffic goes straight to block servers, because each block is fetched by few devices and the cache hit rate is low.

### 4.2 App servers
- **L7 load balancer** at the edge: TLS termination, routing by path (`/v1/*` to the Metadata API, block hosts to block servers), per-account rate limits. Notification servers sit behind **L4** with long idle timeouts, because they're connection-heavy and the LB shouldn't parse every frame.
- **Service boundaries,** and why each exists:
  - **Metadata API** (stateless): commits, listing, sharing, ACLs. It's the only writer to the metadata DB.
  - **Block servers** (stateless): authenticate presigned URLs, verify hashes, encrypt and write blocks. They're separate because they're sized for bandwidth, not CPU, and scale with bytes.
  - **Notification servers:** stateful only in their connection table. If one dies, its devices reconnect elsewhere and call `/changes`, so there's nothing to recover.
  - **Async workers:** thumbnails, search indexing, malware scanning, block GC. They consume Kafka and are idempotent per `(ns_id, jid)`.
- I wouldn't split the Metadata API into more microservices: commit, list and share all touch the same namespace rows in one transaction.

### 4.3 Database

**Metadata: sharded MySQL/Postgres (Vitess-style), shard key `ns_id`.** A commit needs a multi-row transaction (journal + file + revision + outbox), and everything a commit touches belongs to one namespace, so **all transactions are single-shard**. ~250 TB across ~256 shards is ~1 TB each.

| Table | Key | Key fields | Serves |
|---|---|---|---|
| `namespaces` | `ns_id` | `owner_domain_id`, `latest_jid`, `generation` | Allocating `jid`; cursor validation |
| `journal` | `(ns_id, jid)` | `op`, `path`, `file_id`, `rev`, `size`, `author_device`, `ts` | `/changes` range scans. **Append-only, the source of truth.** |
| `files` (current state) | `(ns_id, path_key)` | `file_id`, `rev`, `is_dir`, `size`, `mtime`; index on `(ns_id, parent_path_key)` | Browse/list a folder; the commit CAS |
| `revisions` | `(file_id, rev)` | `block_hashes` (packed array), `size`, `created_jid` | Download; version history (30 days) |
| `mounts` | `(user_id, ns_id)` | `mount_path`, `role`; secondary index on `ns_id` | ACL checks; "which namespaces does this device sync?" |
| `idempotency` | `(ns_id, key)` | `result`, `expires_at` (24 h) | Retry-safe commits |
| `outbox` | `(ns_id, jid)` | payload | CDC → Kafka |

- **`path_key`** is the normalized path (Unicode NFC, case-folded), with the display-case path stored separately. This enforces case-insensitive uniqueness, which Windows and macOS need (6.4).
- **`files` is derived** from the journal and kept in the same transaction for fast browsing. If it's ever wrong, it can be rebuilt from `journal` (6.2).
- **The journal is the ledger:** append-only, never updated, so history, version restore, auditing and every device's sync come from one source.

**Block index: a sharded KV store** (DynamoDB/Cassandra-style, or a separate MySQL fleet) keyed by `(dedup_domain, hash)` → `{location, size, created_at, last_ref_at}`. It's ~200B rows, accessed purely by point lookups in batches, so it doesn't need SQL. It's separate from namespace shards because a dedup domain (a team) spans many namespaces.

**Block store: content-addressed objects** keyed `{domain}/{hash}`, erasure-coded across 3 AZs. At this scale it's an S3-class service (or, as Dropbox did, a custom one; see the references).

- **Replication:** each metadata shard has a primary, one synchronous replica in another AZ (semi-sync, for RPO 0) and async replicas for reads and DR in another region.
- **Schema evolution:** journal entries and Kafka events carry a `schema_version`. New columns are additive and nullable; clients ignore unknown fields. The cursor format is versioned, so an incompatible change answers `410 reset`.
- **Source of truth:** the metadata journal for "what exists", and the block store for bytes. A transaction never spans both: blocks are written first (idempotently), then referenced.

### 4.4 Cache
- **Mounts and ACLs per user** in Redis (cache-aside, key `mounts:{user_id}`, TTL 10 min, evicted on share changes). Every request needs them, and the working set is ~100M active users × ~1 KB ≈ 100 GB, a small cluster.
- **Journal tail per namespace** (`jtail:{ns_id}`, the last ~200 entries, written by the CDC consumer). After a nudge, all devices ask for the same few entries, so this turns 50K identical `/changes` reads on a hot shared folder into cache hits.
- **Blocks need no cache invalidation at all:** they're immutable and content-addressed, so a hash is a perfect cache key. The CDN caches shared-link blocks forever.
- **Not cached:** the `files` CAS and `latest_jid`. Commits always go to the primary.

---

## 5. Deep Dives

### How each non-functional requirement is met

| Requirement and target | Mechanism | Where | Proved by (5.1) |
|---|---|---|---|
| **Durability**: 11 nines for acked files; metadata RPO 0 in region | Ack only after the block is verified and stored erasure-coded across 3 AZs, and the journal is on primary + sync replica; GC with grace period; backups | 4.3, 5.3, 6.3, 7.2 | Kill-AZ drill: 0 acked files lost; continuous block scrubbing; GC race test |
| **Consistency**: per-namespace linearizable commits, read-your-writes, converge p99 < 5 s | `latest_jid` row lock + CAS on `parent_rev`; cursor applied in `jid` order; nudge + backstop poll | 4, 5.2, 5.5 | Concurrent-commit test; convergence checker comparing device trees |
| **Latency**: commit p99 < 300 ms; propagation p99 < 5 s; list < 200 ms; ≥ 80% link use | Single-shard tx; thin nudges; journal-tail cache; parallel block transfer | 5.2, 5.4 | Per-stage histograms; synthetic two-device probe |
| **Scale**: 100M DAU, 50M connections, 7K commits/s, 1 EB | 256 namespace shards; ~100 notification servers; stateless block tier scaled by bandwidth | 2, 5.2, 7.1 | Load test at 2× peak; connection soak test |
| **Availability**: reads 99.99%, commits 99.95% | Stateless tiers; replica reads; ≤ 30 s shard failover; offline-first client | 5.5, 7.2 | Error-budget burn; game days |
| **Security**: ACLs, scoped URLs, no dedup oracle, tenant isolation | Per-domain dedup; 15-min block-scoped URLs; mounts checked on every call; per-domain keys | 5.3, 6.1, 7.2 | Pen tests; ACL-revocation test |
| **Cost**: ≤ $10/TB-month | Erasure coding 1.5×; tiering cold blocks; dedup; delta sync; compression | 6.6 | Monthly $/TB-stored dashboard |

**Durability: 11 nines for acked files; metadata RPO 0 in region**
- **Mechanisms:** a block server acks a `PUT` only after the erasure-coded write (e.g., 6 data + 3 parity fragments across 3 AZs; any 6 of 9 rebuild it) is durable and the received bytes match the hash. A commit returns `412` unless every referenced block is in the index. The metadata ack waits for the semi-sync replica. A background **scrubber** re-reads every block about every 2 weeks, re-verifies its hash and repairs from parity.
- **Math:** with 9 fragments and AZ-spread placement, losing a block requires losing 4 fragments before repair. With fragment loss ~1–2%/year and repair within hours, that comes out well past 11 nines. Storage overhead is 9/6 = **1.5×**, against 3× for triple replication.
- **Under failure:** losing an AZ leaves 6 of 9 fragments: reads still work (degraded, with slower reconstruction), and writes go to the 2 remaining AZs with extra parity until it returns.
- **Proved by:** an AZ-loss game day with 0 lost blocks; scrubber metrics (corruption found and repaired); restore drills from backups (7.2).

**Consistency: linearizable per namespace; converge p99 < 5 s**
- **Mechanisms:** the `latest_jid` row lock gives each namespace one total order; the `files` CAS on `parent_rev` rejects lost updates; devices apply entries strictly in `jid` order and persist the cursor after applying. Read-your-writes: the committing device already holds the result locally, and its `/changes` call sends a minimum `jid` so it isn't served from a lagging replica.
- **Math:** see Latency for the 5 s budget.
- **Under failure:** if a replica lags beyond a device's cursor, the request goes to the primary. If the shard is unreachable, commits fail, and the client queues them and keeps the user working.
- **Proved by:** a convergence checker. Synthetic devices make random concurrent edits, then their trees are compared with the server's `files`. Zero diffs and zero lost edits allowed.

**Latency: commit p99 < 300 ms; propagation p99 < 5 s; list p99 < 200 ms; ≥ 80% of link**
- **Commit (server p99):** edge + LB 10 ms → auth and mounts cache 5 → block index batch read 10 → shard transaction with a cross-AZ semi-sync ack 25 → response 5 = **~55 ms**, well inside 300.
- **Propagation of a 1 MB change (p99, device A → device B):** watcher + 500 ms settle debounce **600** → hash 10 → `check` 150 (mobile-grade RTT) → upload 1 MB at 10 Mbps up **850** → commit 150 → CDC to Kafka 300 → notifier lookup and push 100 → device B RTT 150 → `/changes` 150 → download 1 MB at 50 Mbps 300 → atomic rename 20 = **~2.8 s**, inside 5 s. The two biggest items are the debounce and the uplink, not our servers. That's why the target applies to ≤ 1 MB changes on ≥ 10 Mbps links; anything larger is bounded by bandwidth.
- **List:** a single-shard indexed range read on `(ns_id, parent_path_key)`, ~10 ms.
- **Bandwidth use:** 4–8 parallel block streams over HTTP/2 hide per-request RTT. With a 4 MB block, a 100 ms RTT is < 10% overhead at 50 Mbps.
- **Under overload:** nudges are batched (1 per namespace per 500 ms), and CDC lag grows before anything fails. The backstop poll bounds the worst case at 10 minutes.
- **Proved by:** per-stage histograms; a synthetic two-device probe in every region measuring edit-to-appear time.

**Scale: 100M DAU, 50M connections, 7K commits/s, 1 EB**
- **Mechanisms:** 7K commits/s ÷ 256 shards ≈ 30 tx/s per shard on average, so there's huge headroom (each handles ~5K). Shard count is set by **data size** (1 TB each), not throughput. 50M connections ÷ 500K per notification server ≈ 100 servers. The block tier scales with bandwidth: 330 Gbps peak egress ÷ ~10 Gbps usable per block server ≈ 35, run at 2× for headroom.
- **Under overload:** see 7.1.
- **Proved by:** a load test at 2× the last real peak, and a 50M-connection soak test against notification servers.

**Availability: downloads and browsing 99.99%; commits 99.95%**
- **Mechanisms:** every tier except a shard primary is stateless or replicated. Reads fall back to replicas. A primary failover takes ≤ 30 s, and only for that shard's ~1/256 of namespaces.
- **Math:** 99.99% allows ~4.3 min/month of read unavailability; 99.95% allows ~22 min/month for commits. A couple of shard failovers a month, each hitting 0.4% of users for 30 s, use seconds of the budget.
- **Under failure:** **the client is the last line of availability.** It never blocks the user's file system; it shows "Syncing paused" and retries with backoff.
- **Proved by:** error-budget burn per tier; quarterly failover game days.

**Security and cost** are covered in 5.3 and 6.1 (security), 6.6 (cost) and 7.2.

### 5.1 Test cases

| Test | Input | Expected | Invariant protected |
|---|---|---|---|
| Concurrent edit | Devices A and B commit `parent_rev = 17` for the same path | One `200` (rev 18), one `409`; B writes a conflicted copy as rev 19 or a new path | No lost update |
| Commit retry after timeout | Same `Idempotency-Key` sent twice, the first commit succeeded but its response was lost | Second call returns the original `{rev, jid}`; journal has one entry | Exactly one change per intent |
| Resume a 50 GB upload | Kill the client at block 7,000 of 12,500, restart | `check` returns only the ~5,500 missing; final hash list matches | Resumable, no re-upload |
| Missing block | Commit references a hash that was never uploaded | `412` with the hash; nothing committed | No file points at missing data |
| Ordered replay | Device crashes after applying entries 10–15 but before saving the cursor | On restart it re-applies 10–15 idempotently, then continues | No skipped or doubled change |
| Lost nudges | Drop 100% of nudges for one device for 15 min | Device converges via the 10-min backstop | Convergence never depends on push |
| GC vs. commit race | GC marks a block unreferenced while a commit referencing it is in flight | Block survives; commit succeeds | No acked file loses a block |
| Share revoked | Remove a member, then use their old cursor and a cached block URL | `/changes` stops returning the namespace; URL works ≤ 15 min, then `403` | Access control |
| Case-only rename | `Foo.txt` → `foo.txt` on macOS, synced to Windows | One file, renamed; no duplicate | Path uniqueness across OSes |
| Shard failover | Kill a primary mid-commit | In-flight commits either acked and present, or failed and retried; cursors stay valid | RPO 0, ordering |

**Load tests (pass criteria):** 2× peak commits (14K/s) at commit p99 < 300 ms with < 0.1% errors; 100M simulated connections across notification servers with a hot 50K-member namespace committing 10/s and propagation p99 < 5 s; 700 Gbps block egress with no block-server CPU saturation.

### 5.2 Core component breakdown & data flow

| Component | Owns | Inputs → outputs | Sync / async |
|---|---|---|---|
| Client sync engine | Local tree DB, cursors, upload/download queues | FS events, nudges → API calls, local writes | Async to the user |
| Metadata API | Nothing (stateless) | check/commit/changes/share → shard transactions | Sync |
| Metadata shard | Journal, files, revisions, mounts for its namespaces | Transactions → rows + outbox | Sync |
| Block servers | Nothing | Presigned PUT/GET → block store + block index | Sync |
| CDC + Kafka | Change stream per namespace | Outbox rows → `ns-changes` events | Async |
| Notification servers | Connection table | Events → nudges | Async, lossy-tolerant |
| Async workers | Derived indexes (search, thumbnails), GC state | Events → derived data | Async, idempotent |

**Critical write: commit an edit (traced above in v2, FR1).** Validation is role check + block existence + path normalization and limits (≤ 4,096 bytes, no illegal names). Authorization comes from cached mounts, re-read from the shard on a miss. Persistence is a single-shard transaction. The async work (nudge, thumbnails, search) starts from the outbox. The ack goes out after the semi-sync commit.

**Critical read: device B pulls a change.** Nudge → `GET /changes` → API decodes the cursor vector, verifies it against `namespaces.generation` → for each namespace with news, tries `jtail:{ns}` in Redis (hit when the device is near the head) → on miss, range-scans `journal` on a replica that's caught up to the requested `jid` (otherwise the primary) → returns entries and a new signed cursor. The client then fetches the blocks it lacks with presigned GETs.

**Partitioning**
- **Key: `ns_id`.** Every commit and every `/changes` scan stays on one shard. Users map to multiple namespaces (their root plus shared folders) that may live on different shards. That's fine, because each namespace is ordered independently and the cursor is a vector.
- **Routing:** a directory (`ns_id` → logical shard → physical host) cached in the API, as in Vitess. Logical shards (e.g., 4,096) map onto physical hosts (256), so rebalancing moves logical shards without re-keying.
- **Hot partitions:** a hot *read* namespace is handled by the journal-tail cache and coalescing (5.4). A hot *write* namespace, which is rare (a build system writing 1K files/s into one shared folder), is serialized by the `latest_jid` lock at ~1–2K tx/s. Beyond that, the API batches multiple changes from one client into one transaction, and per-namespace rate limits apply.
- **Cross-partition operations:** moving a file between namespaces (e.g., from your root into a shared folder) is a two-shard saga (6.4).

**Queue / worker model:** the outbox row is written in the commit transaction, which closes the DB-to-queue dual-write gap. CDC (Debezium-style) publishes to `ns-changes` partitioned by `ns_id` with `acks=all`, RF 3. Consumers commit offsets after processing; each is idempotent on `(ns_id, jid)`. Poison events (e.g., an un-thumbnailable file) go to a DLQ after 5 attempts and never block the partition for sync, because the notification consumer is a separate consumer group.

**Sequence: upload and commit with a retry and a conflict**

```mermaid
sequenceDiagram
    participant A as Device A
    participant API as Metadata API
    participant BS as Block servers
    participant DB as Metadata shard (ns_42)
    participant K as Kafka ns-changes
    participant N as Notification server
    participant B as Device B

    A->>API: POST blocks/check (hashes)
    API-->>A: missing: [bb, cc] + presigned PUT URLs
    par parallel block uploads
        A->>BS: PUT bb (4 MB)
        BS-->>A: 201 (hash verified, stored)
    and
        A->>BS: PUT cc
        Note over A,BS: connection drops
        A->>BS: PUT cc (retry, same hash = idempotent)
        BS-->>A: 201
    end
    A->>API: POST files/commit (parent_rev 17, block list, Idempotency-Key)
    API->>DB: BEGIN, bump latest_jid, CAS files rev 17 to 18, insert journal + outbox, COMMIT
    DB-->>API: ok (jid 88123, after semi-sync ack)
    Note over API,A: response lost (timeout)
    A->>API: POST files/commit (same Idempotency-Key)
    API->>DB: lookup idempotency key
    API-->>A: 200 rev 18, jid 88123 (original result)
    DB-->>K: CDC outbox row
    K->>N: ns_42 at jid 88123
    N-->>B: nudge ns_42 changed
    B->>API: GET changes?cursor=ns_42:88100
    API-->>B: entries 88101..88123
    B->>BS: GET only the missing blocks
    Note over B: B had an offline edit on parent_rev 17
    B->>API: POST files/commit (parent_rev 17)
    API-->>B: 409 conflict, current_rev 18
    B->>API: commit "trip (B's conflicted copy).mov"
```

### 5.3 Edge cases
- **Ambiguous commit timeout:** idempotency key `(ns_id, device_id:op_seq)` stored in the same transaction as the journal entry, kept 24 h. A retry after that window gets `409` (because `parent_rev` moved), and the client sees its own `author_device` on the current rev and treats it as success.
- **File changes while uploading:** the client re-hashes just before commit. If the content changed, it starts over with the new hashes. A commit is never for a half-read file.
- **Dedup side channel:** if `check` answered "missing" based on *global* existence, anyone could test whether a given file exists anywhere, and anyone who knew a hash could commit it and download someone else's file (the 2011 "Dropship" problem). Fix: dedup and the existence check are **scoped to the namespace owner's dedup domain** (user or team), and the commit requires every hash to be in *that* domain's index. We give up cross-user dedup savings (small, mostly popular media) for privacy and clean deletion.
- **GC racing a commit:** a block whose last reference was deleted could be collected just as a new commit dedups against it. Fix: GC is mark-and-sweep with a **grace period** longer than version-history retention plus the maximum upload session (30 + 2 days). A commit bumps `last_ref_at` in the block index, and the sweeper re-checks `last_ref_at` and references at delete time with a conditional delete (`DELETE … IF last_ref_at = :seen`).
- **Out-of-order or duplicate events:** devices apply only by `jid` order from `/changes`, never from nudge contents. Nudges are hints, so duplicates or reordering are harmless.
- **Hot namespace thundering herd:** see 5.4 (jittered nudges + coalescing + tail cache).
- **Poison input:** a 50 GB file of zeros dedups to one block (fine); a pathological 10M-entry folder listing is paginated, and its `/changes` responses are capped by `limit`.
- **Partial failures in sharing:** inviting writes the mount and the journal entry in the invitee's root namespace on the invitee's shard, a second shard. Order: mount row first (idempotent upsert), then the journal entry. A reconciler repairs any mount whose announcement is missing.

### 5.4 Cache
- **Mount/ACL cache:** TTL 10 min, explicitly deleted on membership changes (the outbox event drives the delete, so it's at-least-once). Revocation correctness doesn't rely on the cache alone: block URLs carry a 15-minute expiry, and the shard re-checks the role inside every commit transaction.
- **Journal tail (`jtail:{ns}`):** written by the CDC consumer in `jid` order; LRU eviction; no TTL needed, because entries are immutable. A request whose cursor is older than the tail falls through to the DB. Staleness can only mean "missing the newest entries", which the next nudge fixes.
- **Request coalescing first:** when a 50K-member namespace changes, the notifier **spreads nudges over 0–2 s** (jitter), and the API **single-flights** identical `(ns_id, from_jid)` reads, so concurrent callers share one DB query. The tail cache then absorbs devices arriving after that query finishes. That's the case coalescing alone can't handle, and why the cache is worth its upkeep here.
- **Negative caching:** shared-link tokens that don't exist are cached for 60 s to blunt enumeration.
- **Cold start / Redis loss:** mounts fall back to the shard (single-flighted per user); the tail cache rebuilds from Kafka. Reads in the meantime go to **replicas**, capped by a per-shard concurrency limit, so a cache flush can't take a primary down.
- **Blocks:** immutable, so the CDN and client caches never need invalidation. That's the payoff of content addressing.

### 5.5 CAP theorem

| Operation | During a partition that isolates a shard primary | Choice |
|---|---|---|
| Commit (write to a namespace) | Rejected (`503`); client queues locally and retries | **CP:** one total order per namespace, no split-brain |
| `/changes`, browse, download metadata | Served from replicas reachable on our side, possibly seconds stale | **AP**, bounded staleness, cursor-safe |
| Block upload / download | Available (erasure-coded across AZs; any 6 of 9 fragments) | **AP:** blocks are immutable, so there's nothing to conflict |
| Nudges | Best effort | **AP:** lossy by design |
| Sharing changes (mount/unmount) | Rejected on the isolated shard | **CP:** access control must not fork |

**Why commits are CP:** an AP commit path would let two sides accept different edits to the same file and then need merge logic for arbitrary binaries. The offline-first client already gives users the availability they feel, so the server can afford to choose consistency.

**Normal operation (latency vs. consistency):** the semi-sync replica adds ~2–5 ms per commit for RPO 0. Cross-region replication is async (RPO > 0 on regional loss; 6.3).

### 5.6 Trade-offs

| Decision | Selected | Alternative | Rationale | Downside / revisit when |
|---|---|---|---|---|
| Chunking | Fixed 4 MB blocks + in-block delta on desktop | Content-defined chunking (FastCDC) | Simple, fast to hash, block-aligned offsets | An insert near the file start shifts every block. Revisit if large-file edit traffic dominates. |
| Byte path | Presigned direct-to-block-server | Proxy through API | Takes ~330 Gbps off app servers | URLs leak until expiry (15 min). |
| Metadata store | Sharded SQL by `ns_id` | Wide-column store (Cassandra) | Multi-row transactions per commit; CAS | Resharding needs tooling (Vitess). |
| History | Append-only journal + derived `files` | Mutable `files` only | Sync cursors, version history, audit and rebuild come free | ~20 TB/yr of journal; compaction for old entries. |
| Sync signal | Thin nudge + pull by cursor | Push full deltas | Push loss is harmless; one read path | An extra RTT per change. |
| Conflicts | Conflicted copy | Server merge / OT | Correct for arbitrary binaries | Users merge by hand. |
| Dedup scope | Per dedup domain (user/team) | Global | No existence oracle; crypto-shredding per domain | Lose cross-user savings (~5–10%). |
| Durability | Erasure coding 6+3 | 3× replication | 1.5× vs. 3× overhead, about half the storage cost | Slower reconstruction reads; more CPU. |
| Consistency | CP commits per namespace | AP multi-master | No merge on the server | Commits pause during shard failover (client queues). |

---

## 6. Staff+ Deep Dives

### 6.1 Abuse, fraud & fair play
- **Protects:** security, durability (of users' data against attackers), cost.
- **Abuse that passes every check: ransomware.** Malware on a real, authenticated device encrypts every file and the client faithfully syncs each "edit". Every commit is valid, so rules can't stop it.
- **Signals, accumulated per device over a window:** mass modifications (> 1,000 files in 10 min), new content with near-random entropy where the old was compressible, extension renames (`.docx` → `.locked`), ransom-note files appearing in many folders. Compare against the user's own baseline and similar users to keep false positives low.
- **Bounded cost:** cheap counters inline in the commit path (per-device change rate) → streaming scoring on `ns-changes` (entropy from block-server samples, seconds) → human-facing prompt. Only flagged devices get the expensive analysis.
- **Act in steps:** warn the user → **pause sync from that device** (others keep working) → offer a one-click **rewind** of affected namespaces to a point in time (6.2). Never auto-delete or auto-revert: a legitimate bulk re-encode looks similar.
- **Free-hosting abuse:** shared links used as a free CDN for piracy or malware. Per-link and per-account egress quotas, a hash blocklist for known-bad content on public links, and malware scanning of linked files. Links are rate-limited and unguessable (≥ 128-bit tokens).
- **Secondary surfaces:** credential stuffing (2FA, new-device approval, rate limits); stolen OAuth tokens (short-lived access tokens, revocable refresh tokens; "sign out all devices" invalidates cursors); referral or quota-bonus farming with fake accounts (device and payment signals; bonuses granted after a delay).

### 6.2 Product features with distributed consequences
- **Rewind (restore a folder to time T):** server-side, because the server has the journal. Compute each path's revision as of the last `jid` ≤ T, then **append new journal entries** pointing to those old revisions. Never rewrite history. Devices sync it like any change; it's undoable, because the post-attack state is still in the history.
- **Removing a member mid-sync:** their mount is deleted and a journal entry in their root says "unmount ns_77". The client stops syncing it and, by policy, deletes or keeps local copies. In-flight commits fail the role check in the transaction. Already-issued block URLs live ≤ 15 min, which is the honest revocation bound.
- **Smart sync (files online-only):** client-side placeholders that download blocks on open. The server is unchanged, but download latency becomes user-visible, so the CDN or regional block caches matter more.
- **Changing the rules on live data** (e.g., a bug in Unicode path normalization caused duplicate entries): re-derive `files` for affected namespaces from the journal into a new version with the fixed normalizer, diff against live, switch reads per namespace with a flag, and keep the old version for rollback. Duplicates become ordinary journal entries (rename to "… (1)"), never hidden deletes. **Changing chunking** (4 MB → CDC) applies to new revisions only; old block lists stay valid forever.

### 6.3 Rebuilding state vs. safely taking over ownership
- **Protects:** durability, consistency, availability.
- **Rebuilding is easy:** `files` rebuilds from `journal`; the tail cache from Kafka; notification state from client reconnects. **Ownership is the hard part:** exactly one primary may allocate `jid`s for a namespace.
- **Ownership:** each shard's primary holds a lease in a strongly consistent store (etcd/ZooKeeper, as in Orchestrator/Vitess-style failover) with an epoch. Not in Redis: an async-replicated lease store could elect two primaries.
- **Order of failover:** (1) take the lease (epoch e+1) → (2) **fence the old primary** (revoke its write access at the proxy layer, set it read-only, and cut it off from semi-sync replicas so it can't get an ack) → (3) promote the semi-sync replica that has every acked transaction → (4) bump `namespaces.generation` for the shard → (5) serve.
- **Why fencing is about the ack:** under semi-sync, the old primary can't ack a commit without a replica ack, and the replicas now follow the new primary. So a zombie can write locally but can never tell a client "done". Its unacked tail is discarded on rejoin.
- **The cursor is the subtle part:** if a lagging replica were ever promoted, `jid`s could be **reused** for different changes, and devices whose cursors sit past the new head would silently skip changes. Cursors carry the shard `generation`. A cursor from an older generation with a `jid` beyond the new head gets `410 reset`, and the device re-lists the namespace and diffs it against its local DB.
- **The input outlives the owner:** within a region, acked commits are on two hosts (RPO 0). **Regional loss** with async DR replicas means RPO is seconds, not zero. But the *client* still holds every file it committed: after a reset, the device finds local files newer than the server's view and re-uploads them as normal commits (or conflicted copies). Most of the "lost" seconds come back from the edge.
- **Automate in-region failover** (fencing makes a wrong call cheap). **Keep a human in the loop for cross-region failover,** because it trades RPO for availability.
- **Fair resume:** nothing here is time-based like a hold, but devices that queued commits during the pause retry with backoff and jitter so the new primary isn't stampeded, and the `parent_rev` CAS decides any races exactly as before.
- **Chaos tests:** kill a primary mid-commit; partition the primary from etcd but not from clients; promote a deliberately lagging replica in staging and verify every device resets; drop an AZ from the block store; SIGSTOP a notification server.

### 6.4 Corner cases
- **Case and Unicode:** `Foo.txt` vs. `foo.txt`, and `é` composed vs. decomposed. `path_key` is NFC plus case-folded and unique per namespace; the display name keeps the user's case. A collision on commit gets a renamed copy.
- **Cross-namespace move** (root → shared folder): saga across two shards. **Add in the destination first, then delete in the source** (same blocks, so no bytes move within a domain, and a server-side copy across domains). A crash leaves a transient duplicate, never a loss; a reconciler finishes the delete.
- **Renaming a folder with 1M files:** per-file journal entries written in batched transactions by an async job; clients see the rename progressively. Renaming a **shared folder's mount** is O(1), just a mount row.
- **Client clocks:** `client_mtime` is display only. Order is always `jid`; conflict detection is `parent_rev`. A phone set to 1999 can't reorder history.
- **Quota exceeded mid-upload:** blocks may upload (they're unreferenced and get GC'd), but the commit checks quota in the transaction and returns `507`. The client keeps the file local and shows "Dropbox full".
- **Illegal or reserved names across OSes** (`CON`, `aux`, trailing dots, `:`): the server stores them; the Windows client maps them to a safe local name and remembers the mapping.
- **Account deletion vs. dedup, backups and version history:** delete mounts and namespaces; blocks lose references and are GC'd after the grace period. Per-domain encryption keys are destroyed (**crypto-shredding**), so backup copies become unreadable without rewriting backups.
- **The rule that covers them all:** *the journal and `jid` order are the only truth; every other view (files, caches, devices) is derived, and every operation is idempotent and expressed as new journal entries.*

### 6.5 Production readiness
- **SLOs and burn alerts:** commit availability and p99, propagation p99, `/changes` p99, block PUT/GET success, CDC lag; alert on 1 h and 6 h burn rates.
- **End-to-end probe:** two synthetic devices per region edit a file every minute and measure edit-to-appear time, plus a daily 10 GB upload-resume probe.
- **Reconciliation:** continuous jobs check that (1) `files` matches the replay of `journal` per namespace (sampled), (2) every block referenced by a live revision exists in the index and the store, (3) every mount has its announcement. Any "referenced block missing" pages immediately.
- **Containing bad data:** a buggy desktop release that, say, deletes files on a rename race is caught by a per-build deletion-rate guardrail. Kill switch: the server refuses commits from that build (`426 upgrade required`), and affected namespaces are rewound via 6.2. No hand edits.
- **Kill switches and degraded modes:** pause sync globally or per namespace; disable dedup checks (just upload everything); stop GC (never risky to stop); serve `/changes` from replicas only; raise the backstop poll interval.
- **Deploys and draining:** notification servers drain by closing connections gradually (clients reconnect elsewhere and `/changes` once). API and block servers are stateless. Shard primaries are switched over during a deploy with the same fenced procedure (6.3). Desktop clients roll out in stages (1% → 10% → 100%) with auto-halt on error or deletion-rate regressions. API and event formats are versioned so old and new clients coexist for months.
- **Known spikes:** back-to-school and new-phone seasons (initial syncs), mass camera uploads after holidays. Pre-scale block servers and load-test at 2× the last real peak.
- **The client's view during recovery:** states are *Synced / Syncing / Paused (server)/ Offline*. It retries with exponential backoff and jitter, resends unconfirmed commits with the same idempotency key, and **never declares a conflict outcome itself**. It shows "Paused", not "Failed", and the user's local files are always intact.
- **Tuning from real data:** block size, debounce window, nudge batching and backstop interval are judgment calls. Log per-segment (desktop/mobile, file size bands) propagation times and bandwidth; test changes offline on replayed traces, then A/B with guardrails (bytes uploaded, conflict rate, CPU on clients).
- **Launch and drills:** dark-launch the new sync protocol on internal accounts, then a staged opening by user cohort; quarterly AZ and shard failover game days with pass criteria (0 acked commits lost, < 30 s pause, every device converges).

### 6.6 Cost (COGS)
- **One line:** ~**$7.6M/month** of infra for 100M DAU ≈ **$76 per 1,000 DAU a month**, or ~**$9.5/TB-month** of the 0.8 EB stored, at S3-class list prices. Storage is ~85% of it.
- **Storage (~$6.6M):** 0.8 EB = 800K TB after dedup and compression. On S3 Standard (~$21/TB-month) that would be ~$17M. The lever is **tiering**: blocks untouched for 90 days (~75% of bytes) move to an instant-retrieval infrequent-access tier at ~$4/TB-month: 200K TB × $21 + 600K TB × $4 ≈ **$6.6M**. The catch is per-GB retrieval fees on cold reads, which is why the threshold is 90 days and why it's tuned from access logs. Erasure coding is already priced into managed storage; for a custom store, 1.5× vs. 3× halves the hardware.
- **Egress (~$0.6M):** ~1.2 PB/day ≈ 36 PB/month at a negotiated ~$15/TB. Delta sync (only changed blocks), dedup, compression and LAN sync between devices on the same network keep it from being several times larger.
- **Metadata, Kafka, notification and API fleets (~$0.4M):** 256 shards × 3 copies plus ~100 connection servers. Reserved capacity takes ~35% off.
- **What dominates is bytes at rest, not requests.** That's why, at Dropbox's scale, moving from S3 to its own erasure-coded store (Magic Pocket) was worth a multi-year engineering investment. Below roughly 100 PB, I'd stay on managed storage.
- **Turned down:** global cross-user dedup (saves ~5–10% of storage but creates a privacy oracle and blocks crypto-shredding); cold archive tiers with hour-long retrieval (breaks "open any file now"); dropping the semi-sync replica (saves ~$100K/month but breaks RPO 0).
- **Launch simple:** S3 Standard with lifecycle tiering, 32 shards, polling at 60 s with long-poll; add the custom store only once storage spend proves it out.

---

## 7. Bottlenecks & Fault Tolerance

### 7.1 10× traffic spike
1. **Block-server bandwidth and blob-store request rate** (e.g., a new phone launch triggering mass initial syncs). Fix: block servers are stateless, so scale horizontally; uploads past capacity get `429` with `Retry-After`, and clients slow down without losing anything (they're already local). A short burst is absorbed by client queues; sustained 10× means more block servers and store capacity.
2. **Hot shared-namespace reads** (a 50K-member folder changing often). Fix: jittered nudges, single-flight, journal-tail cache; next, nudge batching to 1 per 2 s.
3. **Metadata shard commits** at sustained 10× (~70K commits/s ≈ 270 per shard): still within each shard's capacity. The real limit is storage per shard, so split logical shards onto more hosts (256 → 1,024) for sustained growth; scale vertically for a quick fix.
4. **Next bottleneck:** CDC/Kafka throughput and notification fan-out, then GC and scrubber I/O competing with user reads.

**Before capacity arrives:** shed background work first (thumbnails, search indexing, GC, scrubbing paused), then lengthen the backstop poll, then rate-limit initial syncs per account. Never shed acked commits or downloads of a user's own files.

### 7.2 Fault tolerance

| Component | Detection → impact → response |
|---|---|
| DNS / edge / LB | Health checks → a POP drops → anycast/DNS steers to the next POP (DNS TTL 60 s) |
| Metadata API | LB health check → in-flight calls fail → clients retry with the same idempotency key elsewhere |
| Metadata shard primary | Lease loss in etcd → that shard's commits pause ≤ 30 s → fenced promotion of the semi-sync replica (6.3); reads continue on replicas |
| Block server | Health check → in-flight block transfers fail → client retries the block (idempotent by hash) |
| Block store AZ | Fragment errors → degraded reads via parity → writes go to remaining AZs; repair on return |
| Block index | Node failure → `check`/commit slower → quorum replicas; on total loss, clients upload "missing" blocks again (wasteful but safe) |
| Redis | Failover → cache misses → single-flight, replica reads with concurrency caps; tail rebuilt from Kafka |
| Kafka / CDC | ISR shrink or lag → nudges delayed → backstop poll keeps sync correct; consumers resume from offsets |
| Notification server | Connection drop → devices reconnect elsewhere (backoff + jitter) and call `/changes` once |
| Region | Health checks + human decision → namespaces homed there pause commits; reads from DR replicas; failover is manual (RPO seconds, recovered from clients) |

- **Replication vs. backups:** replicas and erasure coding protect availability and hardware loss. **They also faithfully copy a bad write.** Daily metadata snapshots + binlog archiving (PITR, RPO ≤ 5 min for corruption) plus the 30-day version history protect against bugs and ransomware. Restores are tested monthly against RTO < 1 h per shard.
- **Security:** OAuth tokens, user from the token only; role checked on every call and inside the commit transaction; 15-minute block-scoped URLs; per-domain dedup and encryption keys (KMS envelope); TLS everywhere; input limits (path length, block size, list sizes); per-account and per-IP rate limits.
- **Monitoring:** commit p99 and error rate by shard; propagation probe; CDC lag; notification connection counts and nudge rates; block PUT/GET errors; scrubber corruption and repair rates; GC deletions per hour (with a hard ceiling alert). Every request carries a trace ID from client to API, shard and block servers, and the client attaches its device ID and the `jid`, so on-call can follow one file end to end.
- **Rollout:** feature flags per cohort, desktop client staged rollout with auto-halt, backward-compatible schema and cursor changes, canary shards for DB migrations, one-click rollback.

**Recap:** content-addressed 4 MB blocks go straight from clients to an erasure-coded block store; a file is a block list committed by CAS into a per-namespace append-only journal on sharded SQL; devices converge by pulling the journal from a cursor after a thin push nudge; sharing is mounting another namespace. **The main bottleneck** is bytes (bandwidth at peak and storage at rest), not metadata QPS. **The main trade-off** is CP commits per namespace (brief pauses on failover, conflicted copies instead of merges) in exchange for an ordering and no-lost-edit story that's easy to prove.

---

## Appendix: Interview Delivery

### Whiteboard talking track
- **30-second opening:** "Users put files in a folder and they appear on their other devices and for people they share with. The hard parts are 50 GB files over flaky networks, getting many devices to converge quickly without ever losing an edit, and storing an exabyte durably at a sane cost. Quick questions: max file size? What happens on concurrent offline edits? Folder sharing, links or both? Do we need version history?"
- **Scoping:** "I'll design upload-and-commit first, because it fixes the data model (blocks and a journal) that sync and sharing build on."
- **v1 → v2:** "v1 posts whole files through app servers to S3 and polls every 30 s. It breaks on bandwidth (110 Gbps through our fleet), no resume, full re-uploads on small edits, 1.7M QPS of empty polls, and last-writer-wins. v2 chunks into content-addressed blocks uploaded directly with presigned URLs, commits a block list with a CAS into a per-namespace journal, and replaces polling with a nudge plus cursor pull."
- **Invite input or push back:**
  - "Should we merge concurrent edits? I'd push back: for arbitrary binaries a conflicted copy is the only safe answer, and real-time merging is a different product (Docs)."
  - "Global dedup saves a bit of storage, but I'd scope it per user or team, because global dedup turns the upload API into a 'does this file exist?' oracle. Does that match your privacy bar?"
  - "Should the commit path be multi-region active-active? I'd home each namespace in one region; the offline-first client already hides commit outages."
- **Likely follow-ups:**
  - *What if traffic 10×?* Block servers scale horizontally; shards are sized by data, not QPS; shed background work first (7.1).
  - *What if the commit succeeds but the response is lost?* Same idempotency key returns the original `{rev, jid}`.
  - *What if a notification is lost?* Nothing breaks; the cursor pull is the source of truth and the backstop poll catches it.
  - *How do you resume a 50 GB upload?* `check` again; only missing blocks are re-sent, each idempotent by hash.
  - *How do you avoid deleting a block a new commit needs?* Mark-and-sweep with a 32-day grace period and a conditional delete on `last_ref_at`.
  - *What if a lagging replica is promoted?* The shard generation changes, old cursors get `410 reset`, and devices re-list and re-upload anything newer locally.

### Real-world references
- Dropbox Tech Blog, "Inside the Magic Pocket" (2016): Dropbox's own erasure-coded, content-addressed block storage built after moving off S3. Lesson applied: at exabyte scale, storage cost per TB dominates, and durability comes from erasure coding plus continuous verification.
- Dropbox Tech Blog, "Rewriting the heart of our sync engine" (2020): the rewrite of the desktop sync engine (Nucleus) around a clearer data model and strong testing (randomized testing of sync invariants). Lesson applied: the client is half of a sync system, and convergence needs to be tested as an invariant, like the convergence checker in 5.1.
- The 2011 "Dropship" episode: a tool used Dropbox's global hash-based dedup to fetch files by hash alone, and Dropbox closed it. Lesson applied: a dedup check is an access-control decision, so it's scoped to the owner's domain here.
- **A past-project pattern to relate:** any "immutable blobs + small transactional manifest" system (container registries, artifact stores, video pipelines): write blobs idempotently first, then commit a manifest that references them, and garbage-collect with a grace period.

### Questions for the team (final 5 min)
1. Where does the team spend more effort today: the client sync engine or the server side? How do you test convergence across client versions?
2. What drove the trade-off between managed and self-built storage here, and how is $/TB tracked?
3. How do you decide when a correctness-critical failover (like a metadata shard) may be automated?

### Level calibration
- **Mid-level:** presigned uploads, chunking for resume, a metadata DB, a changes endpoint with polling or WebSocket.
- **Senior:** content-addressed blocks with delta sync, a per-namespace journal with cursors, CAS commits and conflicted copies, sharding by namespace, the dedup privacy problem, and thin nudges with a backstop poll.
- **Staff+ (this answer's target):** fenced shard failover and the `jid`-reuse/cursor-reset problem, the GC-vs-commit race, regional RPO recovered from clients, ransomware as abuse that passes every check with rewind as the remedy, re-deriving state from the journal for bug fixes, and knowing that bytes at rest dominate COGS.

### Common patterns used
- **Large blobs:** presigned, chunked, resumable upload straight to object storage; CDN for shared links.
- **Contention:** conditional update (CAS on `parent_rev`), one serialization point per namespace.
- **Realtime updates:** thin push nudge over long-poll/WebSocket, reconnect and pull from a cursor.
- **Scaling reads:** request coalescing, a journal-tail cache, read replicas, immutable content-addressed caching.
- **Scaling writes:** sharding by `ns_id`, batching commits per client.
- **Multi-step workflows:** outbox + CDC, idempotency keys, sagas for cross-namespace moves, reconciliation as the backstop.

### Concept checklist
- [x] Sync commits vs. async nudges, indexing and GC; streaming abuse detection vs. batch scrubbing
- [x] Consistency per operation (commits CP, reads and blocks AP); idempotency under at-least-once delivery
- [x] Store chosen by access pattern (SQL journal, KV block index, blob store); query-driven tables; partitioned by `ns_id`; schema and cursor evolution
- [x] Horizontal vs. vertical scaling; where the bottleneck moves next
- [x] Replication vs. backups, SPOFs (shard primary, region), graceful degradation, monitoring, safe rollout
