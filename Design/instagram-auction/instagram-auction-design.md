# Designing Auctions on Instagram (Users Buy Items from Other Users)

> A seller turns an Instagram **post** or a **Live** broadcast into an auction. Followers bid, everyone watching sees the price and countdown move in real time, and when the clock hits zero the highest bidder wins and is charged. The central idea is that **every auction has exactly one writer**: a Bid Sequencer that owns the auction's shard, orders bids in memory, and commits winners to Postgres with a conditional write that also fences any stale owner. The hard parts are a **hot Live auction** where 1M viewers bid in the last 10 seconds, **pushing the price to millions of screens** in under a second, and **closing and charging exactly once**. All numbers below are assumptions.

**Framework map:** Requirements (1) → Estimates that decide something (2) → Entities and API (3) → High-level design, one endpoint at a time (4) → Deep dives driven by the non-functional requirements (5) → Staff+ deep dives (6) → Bottlenecks and failures (7) → Delivery appendix.

---

## 1. Clarify the Requirements

**Clarifying questions I'd ask first** (assumed answers in brackets):
- Which surfaces? [Feed posts with a multi-day timer, and Live with 30–120 s per item.]
- Is a bid binding, and do we charge automatically? [Yes. A saved payment method is required to bid; the winner is charged at close.]
- English (ascending) auction only? [Yes. Proxy/max bidding is a likely follow-up (6.2).]
- Global? [Yes, but each auction lives in one home region.]
- Does Instagram already have checkout, payments, notifications and a persistent push connection? [Yes, so we reuse them and design only the auction core.]

### Functional requirements (top 3)
1. **Sellers should be able to create an auction** from a post or a Live: item, currency, start price, minimum increment, optional reserve, and duration.
2. **Buyers should be able to place a bid** that is accepted only if it beats the current price by the increment and arrives before the auction ends. They are told at once whether they lead or were outbid.
3. **Everyone should be able to watch the auction live** (current price, bid count, countdown). **At close, exactly one winner is chosen and charged**, and the seller, winner and outbid bidders are notified.

Reads vs. writes: viewing and the live stream are reads (synchronous first paint, then asynchronous push). Creating and bidding are synchronous writes. Closing, charging and notifying are asynchronous workflows.

**Invariants that must never break**
- The leading price only goes up, and no bid is accepted at or after `ends_at` (judged by the server clock, not the phone).
- One auction has one winner, and the winner is charged at most once.
- An acknowledged bid is never lost.

**Pinned-down semantics**
- **"Ends"** means server time `ends_at`. A **soft close** extends `ends_at` when a bid lands in the final window (2 min for posts, 10 s for Live), up to a hard cap.
- **Live video lags 2–5 s**, so the countdown is a server-driven overlay, not something the seller calls on camera (6.2).
- **If the seller's Live drops**, the auction keeps running on its server timer. The auction's lifetime is independent of the broadcast.
- **The user's latency budget:** a bidder will tap again if nothing happens in about a second, so the ack must come back well inside that and retries must be safe.

### Non-functional requirements

| Requirement | Target |
|---|---|
| **Correctness** | No bid accepted that doesn't beat the current price by the increment, or that arrives at or after `ends_at`; exactly one winner; charged at most once |
| **Latency** | Bid ack p99 < 150 ms server-side (< 500 ms on mobile); price update on viewers' screens p99 < 1 s |
| **Scale** | 20M auction DAU, 5M open auctions, 10K bids/s peak globally, **10K bid attempts/s on the single hottest Live auction**, 5M concurrent watchers (1M on one Live) |
| **Availability** | Bidding 99.95% per region; browsing and watching 99.99%, possibly a few seconds stale |
| **Durability** | Acknowledged bids and results: RPO 0 within a region; shard failover RTO < 30 s |
| **Security and fair play** | Only verified, eligible accounts bid; shill bidding and non-paying bidders detected; no seller or buyer banned without human review |
| **Cost** | Infra under about $5 per 1,000 auction DAU a month, scaling with watchers and bids, not with item count |

### Scope
- **In:** creating auctions on posts and Live, bidding, the live price stream, closing, charging the winner, second-chance offers, notifications.
- **Out:** search and discovery ranking, shipping, returns, seller payouts, tax, and the payments system itself (an idempotent Payment service is assumed).
- **What shapes the architecture most:** (1) per-auction correctness under extreme contention, (2) real-time fan-out to millions, (3) an exactly-once close-and-charge workflow.
- **Scoping statement:** "I'll design the bid path first, because a hot Live auction is the hardest correctness and scaling problem. Then fan-out, then close-and-charge. Abuse and multi-region come at the end if time allows."

---

## 2. Estimation & Scale (only numbers that decide something)

| Quantity | Math | Result | Decision |
|---|---|---|---|
| Open auctions | 1.5M post auctions/day × ~3 days + short Live items | ~5M open | × 1 KB = **5 GB**: fits in one database. We do **not** shard for size |
| Bids, global | 20M DAU × 5 bids/day = 100M/day | 1.2K/s avg, **~10K/s peak** (evening × Live spikes) | One Postgres primary with a sync replica tops out around 10K small transactions/s with no room for 10×, so **8 shards by `auction_id`** |
| Hottest auction | 1M Live viewers; ~5% bid in the last 5 s | **~10K attempts/s on one row** | A contended row commits serially at ~3 ms per commit with a sync replica, so **~300 commits/s max**. Direct DB writes would queue for seconds: **an in-memory sequencer per auction rejects losers and group-commits winners** |
| Accepted vs. attempted (hot) | Most attempts are at the same few prices | **~99% rejected** | Rejection must be cheap and in memory. The DB sees only winners, batched every ≤10 ms (≤100 tx/s per hot auction) |
| Page views | 20M DAU × 30 views/day | 7K/s avg, 35K/s peak | **Read-heavy (~6:1 views to bids, far more counting pushes)**: a Redis view cache; the DB never serves views |
| Live updates | 2M watchers on hot auctions × 4 updates/s × 100 B | 8M msgs/s, ~0.8 GB/s | **Conflate to ≤4 updates/s per auction** and fan out hierarchically. Sending every bid to every watcher would be 10–50× more |
| Bid storage | 100M × 200 B | 20 GB/day, ~7 TB/yr logical, ~25 TB/yr with 3 copies and indexes | Keep **90 days hot** in Postgres (~2 TB), then archive closed auctions to object storage as Parquet for disputes |
| Orders | ~1M auctions closed with a winner/day | ~12/s avg | Trivial load; the hard part is exactly-once, not throughput |

**Read vs. write:** browsing is read-heavy and cacheable; bidding is write-heavy **and skewed**. A handful of Live auctions take most of the peak load. Averages hide this, so the design is driven by the hottest auction, not by the global QPS.

---

## 3. Core Entities & APIs

### 3.1 Core entities (first draft)
- **User** (seller or bidder), with an eligibility flag and a saved payment method
- **Auction**, attached to a Post or a Live
- **Bid**, append-only
- **AuctionEvent**, the stream that viewers see
- **Order**, the winner's purchase and its payment attempts
- **SecondChanceOffer**, an offer to the runner-up when the winner doesn't pay

### 3.2 APIs

REST for request/response; the existing persistent push connection (MQTT over TLS, which Instagram already keeps open for Direct and Live) for the live stream. The user is always taken from the auth token.

```http
POST /v1/auctions
Idempotency-Key: 6f1c...
{ "source": {"type": "live", "live_id": "L9"},            // or {"type":"post","post_id":"P1"}
  "item": {"title": "Vintage Leica M6", "media_ids": ["m1","m2"]},
  "currency": "USD", "start_price_minor": 50000, "min_increment_minor": 1000,
  "reserve_price_minor": 120000, "duration_s": 60, "soft_close_s": 10 }
→ 201 { "auction_id": "A42", "status": "open", "ends_at": "...", "server_time": "..." }
→ 400 invalid fields | 403 seller not eligible | 409 source already has an open auction

GET /v1/auctions/A42
→ 200 { "status": "open", "current_price_minor": 61000, "min_next_bid_minor": 62000,
        "bid_count": 37, "leader": "you" | "@j***", "ends_at": "...", "server_time": "...",
        "version": 37 }

POST /v1/auctions/A42/bids
Idempotency-Key: 9b2e...                                  // per tap, reused on retry
{ "amount_minor": 62000 }
→ 201 { "bid_id": "A42:38", "status": "leading", "current_price_minor": 62000,
        "version": 38, "ends_at": "..." }                  // durably committed
→ 409 { "code": "outbid" | "too_low", "current_price_minor": 63000, "min_next_bid_minor": 64000 }
→ 410 { "code": "closed" }   | 403 { "code": "not_eligible" | "is_seller" | "blocked" }
→ 429 rate limited           | 503 auction shard failing over (retry with the same key)

GET /v1/me/bids?status=active&cursor=...                  // my auctions, paginated
GET /v1/orders/{auction_id}                               // winner and seller see the order state
```

```jsonc
// push topic auctions/A42 (server → client), at most 4 a second per auction
{ "type": "auction_update", "version": 38, "price_minor": 62000, "bid_count": 38,
  "leader": "@j***", "ends_at": "...", "server_time": "..." }
{ "type": "auction_closed", "version": 51, "result": "sold" | "reserve_not_met" | "no_bids",
  "final_price_minor": 74000, "winner": "@j***" }
// user topic (server → one user)
{ "type": "outbid", "auction_id": "A42", "price_minor": 63000 }
```

**Semantics**
- **`201` means durably committed** (on the primary and its sync replica). The client may show "You're winning" immediately.
- **Idempotency:** `(auction_id, bidder_id, idempotency_key)` is unique. A retry after a timeout returns the original result, even if the bidder has since been outbid.
- **Ordering:** bids on one auction are totally ordered by the sequencer. `version` is the auction's change counter (bids, extensions, close); clients drop pushes with a lower version than they've seen.
- **Concurrency:** the client never sends "expected price". The server compares against the true current price, and a loser gets `409` with the next valid amount, so a retry is one tap.
- **Validation:** integer minor units in the auction's currency only; the amount must be ≥ `min_next_bid` and ≤ a sanity cap (e.g., 100× current); the seller can't bid on their own auction.

---

## 4. High-Level Design

### v1: the simplest thing that works
One Auction service on Postgres. A bid runs `UPDATE auctions SET price = :amt, leader = :me, version = version + 1 WHERE id = :id AND status = 'open' AND now() < ends_at AND :amt >= price + increment`, and inserts the bid row in the same transaction. Clients poll `GET /auctions/{id}` every second. A cron job closes expired auctions.

**v1 pros:** correct (the database enforces the invariant atomically), simple, and fine for post auctions with a few bids an hour.

**Where v1 breaks:**
- **The hot Live auction:** 10K attempts/s on one row serialize behind row locks at ~300 commits/s. Losers wait seconds just to be told "outbid", and the shard's connection pool starves every other auction on it.
- **Polling:** 1M viewers × 1 req/s = 1M QPS just to learn that the price changed, and still up to 1 s stale.
- **The cron close** fires up to a minute late, which is useless for a 60 s Live item.
- **Dual writes:** "update DB, then publish to the stream" loses updates if the process dies in between.

### v2: built one endpoint at a time

```mermaid
flowchart LR
    APP["Instagram app"] -->|HTTPS| EDGE["Edge / L7 LB"]
    PG["Push gateways (existing MQTT)"] -->|push| APP
    EDGE --> AAPI["Auction API (stateless)"]
    EDGE --> BAPI["Bid API (stateless)"]
    BAPI -->|gRPC, routed by shard| SEQ["Bid Sequencers: one owner per shard"]
    SEQ <-->|lease + epoch| ETCD[("etcd: shard leases")]
    SEQ -->|fenced conditional write| DB[("Postgres x8 shards: auctions, bids, outbox")]
    AAPI --> DB
    AAPI --> RC[("Redis: auction view cache")]
    SEQ -.->|fast path, after commit| FAN["Fan-out service"]
    DB -->|CDC of outbox| K[["Kafka: auction-events by auction_id"]]
    K --> FAN
    K --> VCW["View-cache writer"]
    VCW --> RC
    K --> ORD["Order service"]
    K --> NOTIF["Notifications (existing)"]
    K --> RISK["Risk / fraud scoring"]
    FAN --> PG
    ORD --> PAY["Payment service (existing, idempotent)"]
    ORD --> DB
```

**1. `POST /v1/auctions` (create).** The Auction API checks seller eligibility and that the post or Live belongs to the caller, then inserts the `auctions` row (status `open`, `ends_at = now() + duration`) and an outbox row `auction_started` in one transaction on the shard chosen by `hash(auction_id)`. The `auction_id` embeds its logical shard number, so routing needs no lookup. Returns `201` with `ends_at` and `server_time`. CDC publishes `auction_started` to Kafka; the owning sequencer picks it up and arms its timer; Notifications tells only users who tapped "remind me" (not all followers, see 7.1). *Callout: media goes through Instagram's existing upload path and CDN; nothing new here.*

**2. `POST /v1/auctions/{id}/bids` (bid).** The Bid API authenticates the user, checks the cached eligibility (verified account, payment method on file, not blocked by the seller, not the seller), applies rate limits, and forwards to the **Bid Sequencer that owns the auction's shard**. The sequencer, per auction, single-threaded:
- Checks the idempotency key (an in-memory map backed by the `bids` unique index).
- Compares against the in-memory price. Losers get `409` **without touching the database**.
- Appends winners to a pending batch. Every ≤10 ms (or immediately if the auction is idle), it commits the batch in one transaction: insert the bid rows, update the auction row with a **version and epoch check**, insert outbox rows, and apply any soft-close extension (see 5.2).
- After commit, acks every bidder in the batch (the last one gets `leading`, earlier ones in the batch get `outbid` but are recorded) and sends a best-effort fast-path update to Fan-out.

**3. Watching (`GET /v1/auctions/{id}` + push).** First paint reads the Redis view (`auction:{id}`), falling back to a Postgres replica on a miss. The client then subscribes to push topic `auctions/{id}`. Fan-out receives updates from two paths, the sequencer's fast path (low latency) and Kafka CDC (durable, the source of record), and forwards the newest `version` at most every 250 ms to the push gateways that have subscribers. Clients drop older versions, and if they see a gap after reconnecting, they refetch.

**4. Close and charge (asynchronous).** The sequencer holds an in-memory timer for every open auction in its shard. At `ends_at` it runs a CAS `UPDATE ... SET status='closed' WHERE status='open' AND now() >= ends_at`, plus an outbox `auction_closed` row with the winner and price. A **sweeper** on each shard also closes anything past `ends_at + 5 s` as a backstop. The Order service consumes `auction_closed`, creates `orders(auction_id PK)` idempotently, and calls Payment with idempotency key `auction_id:attempt_n`. If the charge fails and isn't fixed within 24 h, it sends a second-chance offer to the next-highest distinct bidder.

**Sync vs. async:** creating and bidding are synchronous because the user needs the answer. Fan-out, caches, notifications, risk scoring and payment are asynchronous behind Kafka because they must not slow or fail a bid. Everything is streamed, except archiving and the fraud graph job, which are daily batches.

### 4.1 Clients
- The Instagram iOS/Android app (and web). A bid is an HTTPS call through the nearest edge POP to the auction's **home region**.
- The live stream rides the app's **existing persistent MQTT connection**, so we add topics, not connections. Web uses WebSocket to the same gateways.
- The client shows a countdown computed from `ends_at` and the offset to `server_time`, never from the phone clock. Item media comes from the CDN.

### 4.2 App servers
- **L7 load balancer**: routes by path, terminates TLS, and applies coarse per-IP and per-user rate limits.
- **Auction API and Bid API**: stateless and autoscaled. They're separate services because the bid path has a much tighter latency SLO and different scaling triggers.
- **Bid Sequencer**: the one stateful service. 1,024 logical shards are spread over ~16 instances; each shard is owned via an etcd lease with an epoch (6.3). Its state is only a cache of Postgres plus in-flight batches, so a new owner rebuilds it in under a second.
- **Order service, view-cache writer, Fan-out**: Kafka consumers. Fan-out keeps "which gateways care about which auctions", which is soft state rebuilt from re-subscriptions.
- **Not microservices for their own sake:** create, view and close could live in one service. Only the sequencer, which has unique state and SLOs, is split out.

### 4.3 Database
**Postgres, 8 physical shards** (each a primary + a synchronous replica in another AZ + an async replica in the DR region), holding 1,024 logical shards by `hash(auction_id)`. Why relational: the bid is a multi-row transaction (bid + auction + outbox) with a conditional update, and the Order workflow needs uniqueness constraints. The volume is modest; the challenge is contention, which the sequencer solves.

| Table | Key fields | PK / indexes | Serves |
|---|---|---|---|
| `auctions` | `seller_id, source_type, source_id, status (open/closed/cancelled), currency, start_price, min_increment, reserve_price, current_price, leader_bidder_id, leader_bid_seq, bid_count, ends_at, hard_end_at, soft_close_s, version` | PK `auction_id`; `(status, ends_at)` for the sweeper; unique `(source_type, source_id) WHERE status='open'` | Bid CAS, view, close |
| `bids` (append-only) | `auction_id, bid_seq, bidder_id, amount, idempotency_key, outcome (leading/outbid/rejected_late), created_at` | PK `(auction_id, bid_seq)`; unique `(auction_id, bidder_id, idempotency_key)`; `(auction_id, amount DESC)` for the runner-up | Audit, dedupe, second chance |
| `shard_fence` | `logical_shard, epoch` | PK `logical_shard` | Fencing a zombie owner (6.3) |
| `outbox` | `auction_id, version, event_type, payload` | PK `(auction_id, version)` | CDC → Kafka, no dual write |
| `orders` | `auction_id, winner_id, amount, status (pending/charged/failed/second_chance/void), attempt` | PK `auction_id` (one order per auction) | Exactly-once charge |
| `bids_by_user` (separate store, user-sharded) | `bidder_id, auction_id, last_amount, status` | PK `(bidder_id, auction_id)` | "My bids", built from Kafka |

- **Source of truth:** the `auctions` row and the `bids` log. The transaction boundary is a single auction on a single shard, so there are no cross-shard transactions on the hot path. "My bids" is a derived, eventually consistent view.
- **Append-only bids:** the current price can always be re-derived from the bid log, which matters for disputes, fraud reversals and proxy bidding (6.2).
- **Schema evolution:** expand-then-contract migrations; outbox payloads are versioned Protobuf, so consumers tolerate added fields.
- **Hot partitions:** one hot auction is one row on one shard; the sequencer makes that row cheap (≤100 tx/s). Several hot Live auctions on one physical shard are handled by moving logical shards (5.2).

### 4.4 Cache
- **What:** the auction view (`price, bid_count, masked leader, ends_at, status, version`) under key `auction:{id}`, plus seller and item display data. Working set: ~5M open auctions × 300 B ≈ 1.5 GB, so a small Redis cluster (3 primaries + replicas) is plenty.
- **Pattern:** a **write-behind updater from Kafka**, plus cache-aside fill on a miss. The writer applies an update only if its `version` is newer (a Lua compare), so reordering can't regress it.
- **Why Redis:** shared across stateless API instances, it absorbs 35K views/s, and conditional updates are atomic in Lua. Memcached lacks the version compare; a local cache alone would show different prices on different servers.
- **Never used for decisions.** The Bid API may fast-reject obviously low bids using the cached price, but only the sequencer decides.

---

## 5. Deep Dives

### How each non-functional requirement is met

| Requirement and target | Mechanism | Where | Proved by (5.1) |
|---|---|---|---|
| **Correctness**: monotonic price, no late bids, one winner, charged at most once | Single sequencer per auction + DB CAS on `version`/epoch with DB `now() < ends_at`; CAS close; `orders` PK + payment idempotency key | 4, 5.2, 5.3, 6.3 | Concurrency and zombie-owner tests; reconciliation shows 0 diffs |
| **Latency**: bid ack p99 < 150 ms server; update < 1 s | In-memory reject; ≤10 ms group commit; fast-path fan-out with conflation | 5.2 | Load test p99; synthetic watcher probe |
| **Scale**: 10K bids/s global, 10K/s on one auction, 5M watchers | 8 DB shards; sequencer absorbs 99% losers; hierarchical fan-out | 2, 5.2, 7.1 | 10K/s single-auction load test |
| **Availability**: bidding 99.95%, watching 99.99% | Stateless APIs; ≤30 s shard failover; cache + replicas for reads | 5.5, 7.2 | Error-budget burn; game days |
| **Durability**: RPO 0 in region, RTO < 30 s | Ack only after sync-replica commit; outbox → Kafka (RF 3) | 5.2, 6.3 | Kill-primary drill: 0 acked bids lost |
| **Security and fair play** | Eligibility + step-up auth; rate limits; shill and non-payer scoring | 6.1, 7.2 | Precision/recall on labeled cases; appeal rate |
| **Cost** < $5 / 1K DAU / month | Conflation; push only to foreground viewers; archive old bids | 6.6 | Monthly cost-per-DAU dashboard |

**Correctness**
- **Mechanisms:** one sequencer per shard (lease + epoch in etcd). Every commit runs `UPDATE auctions SET ..., version = :v_new WHERE auction_id = :id AND version = :v_old AND status = 'open' AND now() < ends_at` in the same transaction as `SELECT 1 FROM shard_fence WHERE logical_shard = :s AND epoch = :my_epoch FOR SHARE`. Zero rows means "stale owner or late", so the batch is rolled back and the owner reloads state. The DB clock decides "late". Close is a CAS from `open` to `closed`. Payment uses `orders` PK `auction_id` and idempotency key `auction_id:attempt`.
- **Math:** none; it's a binary invariant.
- **Under failure:** if unsure (lease lost, DB unreachable), the sequencer **rejects with 503** rather than guess; the client retries with the same key.
- **Proved by:** the reconciliation job (6.5) recomputing price, leader and winner from the `bids` log for every closed auction: 0 diffs allowed.

**Latency: bid ack p99 < 150 ms server-side, < 500 ms on mobile**
- **Mechanisms:** losers are rejected in memory in ~1 ms; winners wait ≤10 ms for the group commit; the eligibility check reads a cache.
- **Math (p99, home region):** edge + LB 10 ms → Bid API auth, eligibility and rate limit 10 → gRPC to sequencer 3 → batch wait ≤10 → Postgres commit with cross-AZ sync replica 15 → response 5 = **~55 ms** server-side, leaving headroom. Mobile RTT p99 ~300 ms plus a cross-region hop (+120 ms) for remote bidders = **~475 ms**, just inside 500 ms. If cross-region bidders on poor networks blow the budget, the target becomes "< 500 ms within the home continent" rather than hiding the gap.
- **Math, price update p99 < 1 s:** commit → fast path to Fan-out 5 ms → conflation wait ≤250 → push gateway 30 → mobile delivery 300 = **~585 ms**. Via the CDC path alone (CDC lag p99 ~300 ms) it would be ~900 ms, too close, which is why the fast path exists.
- **Under overload:** the batch window stretches from 10 to 25 ms before admission control sheds bids (7.1). Conflation widens to 1 update/s before any viewer is dropped.
- **Proved by:** server p99 histograms per stage; a synthetic watcher measuring bid-to-screen time.

**Scale: 10K bids/s global, 10K/s on one auction, 5M watchers**
- **Mechanisms:** 8 shards × ~1.5K tx/s at peak (headroom to ~10K each). A hot auction is ~100 tx/s after batching. Fan-out is two tiers: sequencer/Kafka → ~40 Fan-out nodes (each auction's topic on one node by hash, the hottest replicated to several) → push gateways (~100K connections each) → devices.
- **Math:** 8M msgs/s ÷ 200K msgs/s per Fan-out node = 40 nodes. One hot auction with 1M viewers × 4/s = 4M device messages/s, spread over ~10 gateway clusters that each receive one copy per update and fan out locally, so Fan-out itself sends only 4 × 10 = 40 msgs/s for that auction.
- **Under overload:** see 7.1.
- **Proved by:** load test at 2× the last real peak (6.5).

**Availability: bidding 99.95% per region, watching 99.99%**
- **Mechanisms:** everything but the sequencer and DB primary is stateless or replicated. A shard failover (sequencer or DB) pauses bidding on that slice of auctions for ≤30 s; soft close and the "paused" extension (6.3) keep it fair.
- **Math:** 99.95% allows ~22 min/month of bid unavailability. One DB failover (~30 s) and a few sequencer takeovers (~5 s each) a month use under 1 min.
- **Under failure:** watching degrades to "price as of N s ago" from the cache. It never errors.
- **Proved by:** SLO dashboards, burn-rate alerts, quarterly failover game days.

**Durability: RPO 0 in region, RTO < 30 s**
- **Mechanisms:** ack only after a synchronous commit to a replica in another AZ (`synchronous_commit = on`, one sync standby). Outbox rows ride the same commit; Kafka uses RF 3, `acks=all`, `min.insync.replicas=2`. Closed-auction bids are archived to object storage before being dropped from Postgres.
- **Regional loss:** DR replicas are async (lag ~1 s), so **RPO is not zero for a full regional loss**. Affected auctions are frozen and extended rather than failed over automatically (6.3).
- **Proved by:** a monthly kill-primary drill comparing client-side acks with DB rows; quarterly restore tests from backups.

**Security and fair play** → 6.1 and 7.2. **Cost** → 6.6.

### 5.1 Test cases

| Test | Input | Expected | Invariant |
|---|---|---|---|
| Concurrent equal bids | 1,000 clients bid $620 at once | Exactly one `leading`, 999 `409 outbid` | Monotonic price; first arrival wins ties |
| Duplicate retry | Same idempotency key sent 3 times, one after a client timeout | One bid row; all 3 responses identical | Idempotency |
| Bid at the boundary | Bid committed 1 ms after `ends_at` (DB clock) | `410 closed`, recorded as `rejected_late` | No late bids |
| Soft close | Bid at `ends_at - 3 s` with `soft_close_s = 10` | `ends_at` moves to commit time + 10 s, ≤ `hard_end_at` | Fair close |
| Zombie sequencer | Pause owner A (SIGSTOP) past its lease; B takes over; resume A; A commits | A's commit hits the fence; 0 rows; A steps down | Single writer |
| Crash after commit, before ack | Kill the sequencer between commit and response | Client retry with the same key returns the original `201` | No lost or duplicated bid |
| Close exactly once | Sequencer timer and sweeper both fire | One `auction_closed` event, one order | One winner |
| Payment fails | Card declined, still unpaid at 24 h | Second-chance offer to the runner-up; the first winner gets a strike | Charged at most once |
| Out-of-order push | Deliver v40 then v39 to a client | Client shows v40 | Display monotonic |
| **Load: hot auction** | 10K attempts/s for 10 s on one auction, 1M simulated watchers | Ack p99 < 150 ms server, update p99 < 1 s, 0 errors | Latency targets |
| **Load: global** | 2× last real peak spread over 100K auctions | Shard CPU < 60%, Kafka lag < 1 s | Scale headroom |

### 5.2 Core component breakdown & data flow

| Component | Owns | Input → output | Sync / async |
|---|---|---|---|
| Bid API | Nothing (stateless) | HTTPS bid → gRPC to owner → HTTPS response | Sync |
| Bid Sequencer | Leases for its shards; in-memory auction state, idempotency map, timers | Bids, close timers → DB commit, fast-path updates | Sync to DB |
| Postgres shard | Source of truth | Transactions → WAL → CDC | Sync |
| CDC → Kafka | Ordered events per auction | Outbox rows → `auction-events` (key `auction_id`) | Async |
| Fan-out | Subscription map (soft) | Events → conflated updates to gateways | Async |
| Order service | `orders` state machine | `auction_closed` → Payment calls → `order_*` events | Async |

**Critical write: a bid, with a crash and retry**

```mermaid
sequenceDiagram
    participant C as Bidder app
    participant B as Bid API
    participant S as Sequencer S1 (epoch 7)
    participant S2 as Sequencer S2 (epoch 8)
    participant D as Postgres shard
    participant F as Fan-out
    C->>B: POST /bids 62000, Idempotency-Key k1
    B->>B: auth, eligibility (cached), rate limit
    B->>S: PlaceBid(A42, u, 62000, k1)
    S->>S: k1 new and 62000 >= 61000 + 1000, add to batch
    Note over S: batch closes after at most 10 ms
    S->>D: BEGIN, check fence epoch 7, INSERT bid, UPDATE auction WHERE version 37 AND now() < ends_at, INSERT outbox, COMMIT
    D-->>S: committed as version 38
    Note over S: S1 crashes before replying
    B-->>C: 503 timeout
    Note over S2: lease expires, S2 takes epoch 8, fences, reloads A42 incl. k1
    C->>B: retry POST /bids with same key k1
    B->>S2: PlaceBid(A42, u, 62000, k1)
    S2->>S2: k1 already committed as bid 38
    S2-->>B: original result leading, version 38
    B-->>C: 201 leading
    D-->>F: outbox v38 via CDC and Kafka
    F-->>C: auction_update v38 to all watchers
```

**Inside the sequencer, per auction (single-threaded actor):**
1. Idempotency: if `k` was seen, return the stored outcome. The map holds keys for open auctions only, reloaded from `bids` on takeover.
2. If status isn't `open` or `now_local > ends_at + 50 ms`, reject `410`. Local time is only a hint; the DB clock is the real judge in the commit, so a bid inside the skew margin goes to the DB to decide.
3. If `amount < price + increment`, reject `409` with `min_next_bid`.
4. Otherwise update the in-memory price and leader and append to the batch.
5. Commit the batch (as in the diagram). If the commit returns 0 rows, roll back, fail the batch with `503`, reload from DB and check the lease. Clients retry with the same keys.
6. Soft close: if the commit is within `soft_close_s` of `ends_at`, the same `UPDATE` sets `ends_at = LEAST(hard_end_at, GREATEST(ends_at, now() + soft_close_s))`, and the timer is reset.

**Critical read: opening an auction.** Client → Auction API → Redis `auction:{id}` (hit ~1 ms; miss reads a replica and populates with a version compare) → response with `version` and `server_time` → client subscribes to `auctions/{id}` and ignores any push with a lower version. Read-your-writes for my own bid: the `201` includes `version`, and the client won't display a view older than that.

**Partitioning:** `logical_shard = hash(auction_id) mod 1024`, embedded in the ID. Logical shards map to physical DB shards and sequencer instances via a config table in etcd. **Rebalancing:** to move a hot logical shard, the new sequencer takes the lease (fencing the old one); if the physical DB shard also moves, logical replication copies the rows first, then the mapping flips. **Cross-shard queries** ("my bids", "seller's auctions") never hit the auction shards; they're served from user-sharded views built from Kafka.

**Queues:** `auction-events` has 256 partitions keyed by `auction_id`, so each auction's events are ordered. Consumers commit offsets after processing and are idempotent by `(auction_id, version)`. Poison messages go to a DLQ after 5 retries, with an alert. **The DB-to-queue dual-write gap is closed by outbox + CDC**; the sequencer's fast path is explicitly best-effort and may be lost without harm.

### 5.3 Edge cases
- **Two bids at the same amount:** the first to reach the sequencer leads; the second is `outbid`. Arrival order at the sequencer is the rule, stated in the help center.
- **Ambiguous timeout:** the client retries with the same key for up to 1 h. Keys live in the unique index for the auction's lifetime plus 30 days, then are archived with the bids.
- **Bidder taps twice** (two keys, same amount): the second loses because it no longer beats the price; nobody is charged twice because only the final winner is charged.
- **A bid commits after close:** impossible. The commit's `now() < ends_at` is evaluated inside the DB transaction, and close is a CAS on the same row, so they serialize.
- **Thundering herd at the last second:** handled by in-memory rejection and admission control. Soft close spreads the herd over several extensions instead of one spike.
- **Out-of-order events:** every consumer (cache, Fan-out, clients) applies only a higher `version`.
- **Hot key in Redis:** a 1M-viewer auction's first paint hits one key. Each Auction API instance caches it locally for 250 ms (request coalescing), so Redis sees ~(instances × 4) reads/s.
- **Poison event** (e.g., a payload the Order service can't parse): DLQ + alert; the auction stays closed and the order is created by a replayed fix. The reconciler (6.5) flags closed auctions without orders.

### 5.4 Cache
- **Invalidation:** none needed; the view is overwritten by the Kafka-driven writer with a version check. **TTL:** none for open auctions (bounded at ~1.5 GB), 10 min after close. **Eviction:** `allkeys-lru` as a safety valve.
- **Staleness:** normally < 300 ms behind the DB; the UI shows "updating…" if the push stream is silent for 5 s.
- **Misses and negative caching:** unknown auction IDs are cached as "not found" for 30 s to blunt scraping.
- **Stampede:** single-flight per key on each API instance, so one populate per key per instance.
- **Cache loss:** a cold miss costs one replica read; 35K views/s at a 0% hit rate would overwhelm replicas. A cold cache is **warmed from Kafka** (replay the latest event per open auction, ~5M events, ~2 min) while the API rate-limits replica reads.

### 5.5 CAP theorem

| Operation | During a network partition |
|---|---|
| **Place a bid** | **Consistent.** Only the lease holder that can reach the shard primary accepts. On the minority side, bids get `503`. Better "try again" than a bid that might lose to a different "highest" |
| **Close** | **Consistent.** The CAS needs the primary. If it's unreachable, the close is delayed and the auction is extended by the outage (6.3) |
| **Create an auction** | **Consistent** on the target shard, but the API retries on a healthy shard with a new ID, so it is effectively available |
| **Watch / view** | **Available.** Served from cache and replicas, possibly stale, with an "as of" time |
| **Notifications, "my bids"** | **Available**, eventually consistent |
| **Charge the winner** | **Consistent and idempotent.** Delayed, never doubled |

**Without partitions (latency vs. consistency):** we pay ~15 ms per commit for the cross-AZ sync replica (consistency over latency) and accept ~300 ms of staleness for viewers (latency over consistency).

### 5.6 Trade-offs

| Decision | Selected | Alternative | Rationale | Downside / revisit when |
|---|---|---|---|---|
| Bid concurrency | In-memory sequencer per shard + DB CAS as a fence | DB conditional update only (v1) | 10K attempts/s on one row vs. ~300 commits/s | A stateful tier to operate. Revisit if no auction ever exceeds ~200 bids/s |
| Source of truth | Postgres, sharded | Redis + Lua as the bid store | ACID, constraints, sync replica for RPO 0 | ~15 ms commits. Redis is faster but async replication can lose acked bids |
| Event delivery | Outbox + CDC, plus a best-effort fast path | Publish to Kafka after commit | No lost events; the fast path meets < 1 s | Two paths to reason about |
| Live updates | Push with conflation (≤4/s) | Every bid to every viewer; polling | 10–50× less egress | Viewers miss intermediate prices, which is fine for display |
| Close timing | Sequencer timer + sweeper backstop | Cron or delayed queue | ~10 ms precision for Live | Timers must be rebuilt on takeover |
| Auction placement | Single home region | Multi-region active-active bids | A total order per auction needs one writer | Remote bidders get +120 ms. Revisit if cross-continent Live auctions become common |
| Payment | Charge saved method at close (pre-auth above $250) | Winner checks out manually | Lower non-payment | Pre-auths cost fees and annoy bidders |

---

## 6. Staff+ Deep Dives

### 6.1 Abuse, fraud & fair play
- **Protects:** security and fair play.
- **Abuse that passes every check:** **shill bidding**, where the seller's second account bids legally to push the price up. Every bid is valid. So are bots bidding in the last 100 ms, and "winners" who never pay.
- **Signals, accumulated per seller over many auctions:** shared device, IP, payment instrument or address with the seller; bids often on this seller but rarely wins; bids just under the leader; new accounts; mutual follows plus DMs with the seller; final price vs. category median. Compare against sellers in the same category and size band.
- **Bounded cost:** inline rules on every bid (< 1 ms, in the Bid API) → streaming scoring on `auction-events` (seconds) → a daily graph job over seller–bidder pairs → human review above a threshold (~0.1% of auctions).
- **Act in steps:** flag → hold the seller's payout (not the bid) → void the sale and refund the buyer through the normal Order/Payment pipeline (idempotent) → restrict → ban, with appeals. Don't cancel bids mid-auction in real time; that punishes honest bidders and tips off the fraudster.
- **Non-payers:** strikes; after 2, a pre-auth hold is required to bid; after 3, bidding is disabled.
- **Secondary surfaces:** account takeover (step-up auth for bids above $500 or from a new device); counterfeit or prohibited items (Instagram's existing post integrity classifiers before `open`); scraping `GET /auctions` (rate limits, negative cache).

### 6.2 Product features with distributed consequences
- **Proxy (max) bidding:** the bidder sets a hidden maximum and the server bids for them. **It must run server-side, in the sequencer**; a client-side robot loses on latency and leaks the max.
- **The new rule:** price = min(second-highest max + increment, highest max). One incoming bid can produce two bid rows (challenger plus auto-raise) in the same commit and **one** `auction_update`. Max amounts are encrypted at rest and never appear in events. Equal maxes: the earlier one wins.
- **Seller-controlled Live close ("sold!"):** the close is a message in the same per-auction ordered stream as bids, so a bid sequenced before it counts and one after doesn't. Video lags 2–5 s, so an instant close on camera is unfair; the seller's tap starts a **visible 5 s server countdown** instead.
- **Changing rules on live data** (e.g., fixing a proxy-bidding bug): re-derive prices from the `bids` log into a shadow table, diff against live, and switch reads with a flag for **new** auctions only. Already-closed results are corrected through the Order pipeline (refund the difference), never by rewriting rows in place.

### 6.3 Rebuilding state vs. safely taking over ownership
- **Protects:** correctness, durability, availability.
- **Rebuilding is easy:** a shard's ~5K open auctions and their idempotency keys load from Postgres in < 1 s. No snapshots needed.
- **Ownership:** a lease per logical shard in etcd (TTL 5 s, renewed every 1 s), taken with a CAS that increments the epoch. Not in Redis: an async-replicated lease store can grant the same lease twice after a failover.
- **Order of takeover:** (1) CAS the etcd lease to epoch e+1 → (2) `UPDATE shard_fence SET epoch = e+1 WHERE logical_shard = s AND epoch < e+1` in Postgres → (3) load open auctions and keys → (4) re-arm timers and close anything overdue → (5) serve. The old owner stops accepting at 4 s, before its 5 s lease ends.
- **Fencing lives in the DB, where the ack is decided.** The old owner's commit checks `shard_fence.epoch = e`, gets 0 rows, and **can't ack** a bid. Merely tagging rows with an epoch wouldn't be enough, since a zombie could still tell a client "you're winning".
- **The input outlives the owner:** the sequencer acks only after the DB commit, so there's no unprocessed, acknowledged input in its memory. Un-acked bids are retried by clients with their keys. RPO 0 within a region.
- **Regional loss:** async DR replicas may be ~1 s behind, so RPO isn't zero. Don't fail over automatically; freeze the region's auctions. If forced, bidders whose acked bids are missing are told, and those auctions are extended or voided.
- **Fair resume:** after any pause, `ends_at` is pushed out by the pause length (capped at 10 min), so the last bidders keep their window. The benefit of the doubt goes to bidders, not the current leader.
- **Chaos tests:** SIGSTOP the owner past its lease; partition the owner from etcd but not Postgres; kill a primary mid-batch; kill the new owner during reload; drop the fast path entirely.

### 6.4 Corner cases
- **Bid at exactly `ends_at`:** rejected; the rule is strict `now() < ends_at` by the DB clock.
- **Endless soft close:** capped by `hard_end_at` (24 h for posts, 5 min for a Live item).
- **Currencies:** one currency per auction, integer minor units; bidders see a converted *estimate* but bid and pay in the auction's currency. No floats anywhere.
- **The seller deletes the post or ends the Live:** with no bids, the auction is cancelled; with bids, it continues (or, by policy, is cancelled with notices to all bidders and a seller strike). Its lifetime never depends on the post or broadcast.
- **The leader is banned, deleted or blocked by the seller mid-auction:** their bids are voided and the price and leader are **re-derived from the bid log** (next-highest valid bid) as a new version. Same code path as proxy re-derivation.
- **Reserve not met:** close as `reserve_not_met` with no order; the seller may send a second-chance offer to the top bidder.
- **A winning bid is reversed for fraud after close:** void the order, refund via Payment, offer to the runner-up, all through the normal pipeline.
- **The rule that covers them all:** *the `bids` log and the DB clock are the only inputs; price, leader, winner, cache and screens are all derived from them, by version.*

### 6.5 Production readiness
- **SLOs and burn alerts:** bid availability 99.95%, bid p99, bid-to-screen p99, close lag (`closed_at - ends_at` p99 < 1 s), charge success; alert on 1 h and 6 h burn rates.
- **End-to-end probe:** a synthetic seller runs a $0 test auction in each region every minute, with synthetic bidders and a watcher measuring bid-to-screen time.
- **Reconciliation:** hourly, recompute winner and price from `bids` for every closed auction and compare with `auctions`, `orders` and Payment; also check "closed without order" and "charged twice". Alert on any diff.
- **Containing bad data:** a bad sequencer build is caught by the shadow diff and canary; wrong outcomes are fixed by re-deriving from the bid log and correcting via refunds (6.2), not by hand edits.
- **Kill switches:** pause new auctions; pause bidding per auction, seller or region (freezes timers); disable the fast path; widen conflation.
- **Deploys and draining:** a draining sequencer hands each shard to its successor (release lease → successor fences and loads), pausing bids ~1 s per shard instead of waiting for auctions to end. Canary 1% of shards, run new rule logic in shadow and diff outcomes, auto-roll back on bid errors or reconciliation diffs. Event formats are versioned so old and new consumers coexist.
- **Known spikes:** pre-scale Fan-out and sequencers for scheduled celebrity Lives (from the events calendar) and holiday sales; load-test at 2× the last real peak.
- **The client during recovery:** on `503`, the app shows "Bidding paused" with the clock frozen and retries with backoff and jitter, using the same key. It never shows "you won" until it receives `auction_closed` from the server.
- **Tuning from real data:** log bid timing relative to `ends_at`, soft-close window, conflation rate and non-payment per segment; tune offline on replayed logs, then A/B (guardrails: final price, sell-through, complaints).
- **Launch and drills:** dark launch with internal auctions, then creators in one country, then globally; quarterly failover game days with pass criteria (0 acked bids lost, < 30 s pause).

### 6.6 Cost (COGS)
- **One line:** ~**$70K/month** of infra for 20M auction DAU ≈ **$3.50 per 1,000 DAU a month** at on-demand list prices, inside the $5 target.
- **Postgres (~$27K):** 8 shards × 3 copies of a mid-size memory-optimized instance (~$1.1K each). Lever: reserved capacity (~−35%); archiving after 90 days keeps disks small.
- **Real-time egress and Fan-out (~$20K):** ~1M average watchers × ~1 update/s × 100 B ≈ 260 TB/month, plus ~40 Fan-out nodes. Levers already applied: conflation (sending every bid would be ~10×), pushing only to foreground viewers, compact delta payloads.
- **Kafka/CDC, Redis, APIs, sequencers (~$23K):** right-size from the load test rather than planning numbers.
- **What really dominates isn't infra:** card fees (~3% of an assumed ~$40M/day of GMV ≈ $1.2M/day) and fraud and non-payment losses. That's why 6.1 and the pre-auth policy matter more to unit economics than any server choice.
- **Turned down:** dropping the sync replica (saves ~$9K but breaks RPO 0); active-active multi-region bidding (roughly doubles DB cost for little benefit).
- **Launch simple:** start with 4 shards and the CDC-only path; add shards and the fast path once real traffic confirms the hot-auction assumptions.

---

## 7. Bottlenecks & Fault Tolerance

### 7.1 10× traffic spike
1. **The hottest auction's sequencer thread** (a 10M-viewer celebrity Live). Fix: admission control. The Bid API fast-rejects bids below the cached price, the sequencer caps its per-auction queue (excess gets `429`, "lots of bids, try again"), and the batch window widens to 25 ms. The DB is untouched, since accepted bids stay ~100 tx/s.
2. **Fan-out egress** (10× watchers). Fix: more Fan-out nodes and gateways (horizontal), conflation down to 1–2/s, then "price as of" polling every 5 s for background viewers.
3. **Postgres shards** (sustained 10× global bids ≈ 100K/s). Fix: move logical shards onto more physical shards (8 → 32). A short burst is absorbed by batching instead.
4. **Next bottleneck:** Kafka partitions and per-shard CDC throughput, then push-gateway connection counts.

**Start notifications:** a creator with 10M followers would mean a 10M-push burst, so notify only "remind me" users and rate-limit the rest through the existing notification service. Before new capacity is ready, shed low-value work first (batch outbid pushes, let "my bids" lag, sample risk scoring), never accepted bids or closes. Scale sequencers and DBs vertically for a quick fix and horizontally (more shards) for sustained growth.

### 7.2 Fault tolerance

| Component | Detection → impact → response |
|---|---|
| Edge / LB | Health checks → a POP drops → anycast/DNS steers to the next POP (DNS TTL 30 s) |
| Bid / Auction API | LB health check → in-flight requests fail → clients retry with the same key on another instance |
| Bid Sequencer | Lease expiry (5 s) → its shards pause ≤5 s → a new owner fences and reloads (6.3) |
| Postgres primary | Patroni-style quorum in etcd → that shard pauses bids ≤30 s → promote the sync replica (no loss); auctions extended |
| Redis | Replica promotion → brief misses → single-flight and rate-limited replica reads; warm from Kafka |
| Kafka broker | ISR shrinks → none (RF 3, `acks=all`) → leader election; consumers resume from offsets |
| Fan-out / push gateway | Heartbeats → some viewers stop updating → clients reconnect, resubscribe and refetch by version |
| Payment service | Timeouts, circuit breaker → charges delayed → orders stay `pending`, retried with the same key and backoff; never charged twice |
| Region | Health checks + human decision → auctions homed there freeze → extended on recovery; watching works from other regions' caches |

- **Replication vs. backups:** replicas protect availability; daily base backups + WAL archiving protect against bad writes (e.g., a deploy that corrupts prices). Monthly restore tests: RPO ≤ 5 min (PITR) for corruption, RTO < 1 h.
- **Security:** OAuth tokens and user from the token only; seller-only create/cancel; eligibility and step-up auth; per-user and per-auction rate limits; input caps; TLS everywhere; max bids encrypted at rest.
- **Monitoring:** bid p99 and errors per stage, sequencer queue depth, commit latency, lease churn, close lag, CDC/Kafka lag, Fan-out drops, reconciliation diffs. Every bid carries a trace ID through Bid API, sequencer, DB and Kafka, so on-call can follow one bid end to end.
- **Rollout:** feature flags per region and seller tier, canary by shard, backward-compatible schema and event changes, one-click rollback.

**Recap:** one sequencer per auction shard orders bids in memory and commits winners to sharded Postgres with a fenced CAS; an outbox feeds every other consumer; conflated push carries the price to millions of screens. **The main bottleneck** is the single hottest Live auction, which in-memory rejection and batching turn from 10K DB writes/s into ~100. **The main trade-off** is a stateful, single-home-region writer per auction (brief pauses on failover, extra latency for remote bidders) in exchange for a simple, provable correctness story.

---

## Appendix: Interview Delivery

### Whiteboard talking track
- **30-second opening:** "Sellers turn a post or a Live into an auction; buyers bid; everyone sees the price live; at the end one winner is charged. The hard parts are a celebrity Live where a million people bid in the last seconds, getting the price to everyone in under a second, and closing and charging exactly once. Quick questions: posts, Live or both? Is a bid binding, and do we charge automatically? Is proxy bidding in scope? Global or one market?"
- **Scoping:** "I'll design the bid path first because the hot Live auction drives everything; then fan-out, then close-and-charge."
- **v1 → v2:** "v1 is a conditional `UPDATE` in Postgres. It's correct, but one hot row commits only ~300 times a second against 10K attempts, and polling costs 1M QPS. v2 keeps the same DB check as a fence but puts a single-threaded sequencer in front that rejects the 99% of losing bids in memory and group-commits the rest, and replaces polling with conflated push from an outbox."
- **Invite input or push back:**
  - "Do we need active-active bidding across regions? I'd push back: a total order per auction needs one writer, so I'd home each auction and accept +120 ms for remote bidders. Does that work for you?"
  - "Should viewers see every single bid? I'd propose at most 4 updates a second; nobody reads faster, and it cuts egress ~10×."
  - "Should the Live 'sold!' be instant? With 2–5 s of video lag, I'd make it a 5 s server countdown."
- **Likely follow-ups:**
  - *What if traffic 10×?* Admission control at the sequencer, conflation, then more shards (7.1).
  - *What if the sequencer dies after committing but before replying?* The client retries with the same key; the new owner finds it in `bids` and returns the original result.
  - *What if two servers think they own the shard?* The DB fence rejects the stale epoch's commit, so it can never ack.
  - *What if the winner doesn't pay?* Retries, then a second-chance offer to the runner-up after 24 h; strikes and pre-auth for repeat non-payers.
  - *What if Payment is down?* Orders queue as `pending` and are retried idempotently; nothing is charged twice.
  - *Why not Redis for bids?* It's fast, but async replication can lose an acked bid on failover, which breaks RPO 0.

### Real-world references
- Martin Kleppmann, "How to do distributed locking" (2016): leases alone aren't safe without **fencing tokens** checked by the storage layer. Applied as the `shard_fence` epoch check inside the commit.
- Stripe Engineering, "Designing robust and predictable APIs with idempotency" (2017): client-generated idempotency keys stored with the result. Applied to bids and payment attempts.
- Facebook Engineering, "Building Facebook Messenger" (2011): MQTT over a persistent connection for efficient mobile push. Applied by adding auction topics to the existing connection instead of opening new sockets.
- **A past-project pattern to relate:** any "single writer per key + outbox" system (order books, inventory reservations, ticketing): serialize per key, make the DB the fence, and publish from the commit log, not from application code.

### Questions for the team (final 5 min)
1. On commerce surfaces today, which hurts more: hot-spot load during big Lives, or fraud and non-payment?
2. How is real-time infrastructure (push, Live comments) shared between product teams, and who owns its SLOs?
3. How do you decide when a correctness-critical service like this may fail over automatically?

### Level calibration
- **Mid-level:** a working design: conditional `UPDATE`, polling or SSE, a cron close.
- **Senior:** finds the hot-row contention with numbers, chooses between sequencer, OCC and queue with trade-offs, uses an outbox, a precise close with soft close, and conflated push.
- **Staff+ (this answer's target):** fenced ownership and takeover order, fair resume after pauses, re-deriving state from the bid log for bans and rule changes, shill-bidding detection, honesty about regional RPO, and knowing that card fees and fraud, not servers, dominate COGS.

### Common patterns used
- **Contention:** one owner per contended entity (sequencer), with a conditional write as the fence.
- **Scaling reads:** a versioned Redis view, request coalescing, CDN for media.
- **Realtime updates:** pub/sub fan-out over an existing persistent connection, conflation, reconnect and refetch by version.
- **Multi-step workflows:** outbox + CDC, idempotency keys, an order state machine, reconciliation as the backstop.
- **Long-running work:** per-auction timers owned by the shard owner, with a sweeper backstop.

### Concept checklist
- [x] Sync bids vs. async fan-out, close and payment; streaming vs. daily batch for fraud
- [x] Consistency per operation (bids CP, viewing AP); idempotency under at-least-once delivery
- [x] Store chosen by access pattern; query-driven tables; partitioned by `auction_id`; schema evolution
- [x] Horizontal vs. vertical scaling; where the bottleneck moves next
- [x] Replication and failover, SPOFs (sequencer, primary), graceful degradation, monitoring, safe rollout
