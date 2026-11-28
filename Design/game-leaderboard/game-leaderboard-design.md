# Designing a Real-Time Leaderboard for a Global Multiplayer Game

> Players around the world finish matches every second, and each result should move them up or down a leaderboard within seconds. The central idea is that **each player's score has exactly one writer**, in the player's home region, and every region keeps its own read copy of the leaderboard, built from the same versioned updates. Writes stay correct without global locks, and reads stay local and fast. Three things are hard: counting every result exactly once at high throughput, answering rank queries over 200M players in milliseconds, and keeping four regions in agreement. All numbers below are assumptions.

---

## 1. Clarify the Requirements

**Questions I'd ask, with the answers I'll assume:**

| Question | Assumption |
|---|---|
| What is a score? | Points earned per match (a win adds, a loss subtracts), summed over a 90-day season. Scores never go below 0 |
| Which leaderboards? | One global board and one per region (NA, EU, APAC, SA), each kept for four windows: the 90-day season, this week, today and this hour |
| Does "today" mean since a reset, or the last 24 hours? | Since a fixed reset (a tumbling window): hours on the hour, days at 00:00 UTC, weeks on Monday at 00:00 UTC. One reset time for everyone keeps the global and regional boards in step |
| How "real-time"? | A result appears within a few seconds, not instantly on every frame |
| Who reports results? | Dedicated game servers we run, never the game client |
| Do ties need an order? | Yes: whoever reached the score first ranks higher |

### Functional Requirements (top 3)
1. Game servers should be able to **report a match's results**, so each player's scores, in every window, change **exactly once**.
2. Players should be able to **view leaderboards** for the season, this week, today and this hour: the global and regional top 100, **their own rank and score**, and the players just above and below them.
3. Players should be able to **watch a leaderboard update live**, including their own rank after each of their matches.

### Non-Functional Requirements

| Requirement | Target |
|---|---|
| Freshness | A finished match updates the player's own score and rank within 1 s at p99 in their home region, and every live leaderboard view worldwide, including the top 100, within 3 s |
| Read latency | Top 100, "my rank" and "around me" answer within 50 ms at p99 from the nearest region |
| Scale | 100M daily players in 4 regions; about 50K score updates/s at peak and 120K/s during events; 200M ranked players per season; 2M live viewers |
| Consistency | Each match result counts exactly once, and a player's score never goes backward because updates arrive out of order. Ranks may lag by up to 3 s, but every region converges on the same order |
| Availability and durability | Leaderboard reads are available 99.99% of the time, stale rather than down. An accepted match result is never lost |
| Security and fair play | Only our game servers can submit results, impossible score changes are rejected, and boosted accounts are caught and rolled back |
| Cost | Spending grows with matches played, not with connected sockets or viewers who aren't looking. Target: under $0.30 a month per 1,000 daily players for storage, caching and bandwidth |

Sections 5 and 6 show how each of these is met, using these exact names.

### Scope
- **In scope:** reporting results, global and regional boards for the season, week, day and hour, my rank and neighbors, live updates, and closing each window.
- **Out of scope:** matchmaking and gameplay, friends leaderboards (a small read-time sort over a player's friends), and sliding "last 24 hours" boards (5.2 shows how they'd work).
- **What shapes the design most:** exactly-once counting at 120K updates/s, rank queries over 200M players, and agreement across four regions.
- **Scoping decision:** "I'll design the write path first, because double counting or lost results can't be fixed later. Then the read path, then live updates, and then how the regions stay consistent."

---

## 2. Estimation & Scale (Read vs. Write Heavy)

I'll only work out numbers that change a decision.

| Quantity | Math | Result | Decision |
|---|---|---|---|
| Score updates | 100M players × 10 matches a day = 1B a day ÷ 86,400 | About 12K/s average, 50K/s peak, 120K/s during events | Far too many row updates for one database. **Append results to a log and aggregate scores in a stream processor** |
| Match results | 1B player results ÷ 10 players per match | 100M matches a day, about 5K/s at peak, 1 KB each | About 100 GB a day of raw results. **Keep 7 days in Kafka and archive the rest** to object storage for audits and rebuilds |
| Leaderboard memory | Players per window (200M season, 150M week, 100M day, 15M hour) × 2 (global and regional) × about 120 B per entry | About 110 GB per region: 48 GB season, 36 GB week, 24 GB day, 4 GB hour | Fits in memory, but every region keeps a full copy, so **shard each region's boards across 32 Redis nodes** of about 3.5 GB each |
| Index writes | Each update touches 8 sorted sets (4 windows × global and regional), in every region | 400K Redis writes/s per region at peak, 960K/s during events | One Redis node handles roughly 100K writes/s, so **32 shards** run at about 30% during events |
| Leaderboard reads | 100M players × 5 views a day, each also asking "my rank" | About 30K top-100 reads/s and 30K rank lookups/s at peak | The top 100 barely changes, so **it is cached for 1 s**. A rank lookup asks all 32 shards, about 240K small operations/s per region |
| Live viewers | 2M connected players | 2M WebSockets | At about 100K per gateway, that's **20 or more live gateways** |

**Read vs. write:** the system as a whole is write-heavy, with more score updates than reads. But reads concentrate on the top 100, so a tiny cache absorbs most of them. **Skew:** there are no hot writers, because one player plays one match at a time. The hot spots are reads of the top 100 and the write bursts during events.

---

## 3. Core Entities & APIs

### 3.1 Core Entities (first draft)
- **Player**, with a home region.
- **Match result**: a match ID, its end time, and each player's score change.
- **Player score**: a player's total for the season, plus this week's, today's and this hour's, all sharing one version number.
- **Leaderboard**: one per board (global or a region) and window (season, week, day or hour).
- **Live subscription**: a viewer watching a board.

### 3.2 APIs

Game servers report results over REST, and players read over REST. Live updates use a WebSocket, because the server needs to push.

```http
POST /v1/matches/{match_id}/results          (game servers only: mTLS and a signed body)
{"season": "s12", "ended_at": "2026-11-27T21:40:05Z",
 "players": [{"player_id": "p1", "delta": 25}, {"player_id": "p2", "delta": -10}]}
→ 202 {"match_id": "m88", "status": "accepted"}     stored durably; on the board within 3 s
→ 409 if this match_id was already reported with different results
→ 410 if the match ended more than 7 days ago

GET /v1/leaderboards/{board}?season=s12&window=day&limit=100
    (board: global, region-eu, ...; window: season, week, day, hour)
→ 200 {"window": "day", "period": "2026-11-27", "resets_at": "2026-11-28T00:00:00Z",
       "as_of": "2026-11-27T21:40:06Z",
       "entries": [{"rank": 1, "player_id": "p9", "score": 9120}, ...]}

GET /v1/leaderboards/{board}?window=day&period=2026-11-26
→ 200 the saved final top 1,000 of a closed window

GET /v1/leaderboards/{board}/me?season=s12&window=season&around=5
→ 200 {"rank": 48213, "score": 1525, "percentile": 99.97, "neighbors": [...], "as_of_match": "m88"}
```

```jsonc
// player → live gateway
{ "type": "subscribe", "board": "global", "window": "hour", "season": "s12" }
// live gateway → player, at most once a second
{ "type": "top_update", "version": 99102, "changes": [{"rank": 7, "player_id": "p4", "score": 8875}] }
// live gateway → player, after one of their own matches is counted
{ "type": "my_rank", "rank": 48213, "score": 1525, "as_of_match": "m88" }
```

- **Reporting is idempotent per match.** A game server can safely retry with the same `match_id`; the result still counts once.
- **202 means durable, not yet visible.** The result is safely in the log; it reaches the board within the freshness target.
- **Windows reset on their own.** `resets_at` tells the app when the next window starts, and a past `period` returns that window's saved final standings.
- **Identity comes from credentials, never the body.** Game servers prove who they are with mTLS, and players with an auth token. `/me` always means the caller.

---

## 4. High-Level Design

**v1, the simplest version:** game servers update a Postgres row with `score = score + delta`. The leaderboard is `ORDER BY score DESC LIMIT 100`, a player's rank is `COUNT(*) WHERE score > mine`, and clients poll every 5 s from one region.

**Where v1 breaks:**
- 50K row updates a second on a 200M-row index is far beyond one database.
- `score = score + delta` isn't safe to retry, so a timeout and a retry count the match twice.
- `COUNT(*)` walks every higher-ranked row, so ranks are slow for most players.
- One region is far from most players, and polling is both slow and wasteful.

**v2, built one requirement at a time:**
1. **Reporting results.**
   - A game server posts its result to the **Results API in its own region**, which appends it to a regional Kafka topic and returns 202.
   - A **router** splits the result into one score change per player, tagged with that **player's home region**. The home region's aggregator reads these changes from every region.
   - There, a **score aggregator** (a Flink job keyed by player) does three things: skips any match it has already counted for that player, adds the change to the player's season, week, day and hour totals, and raises the player's version number. It then saves the new totals in the **score store** and publishes them as a **score change**.
2. **Viewing leaderboards.**
   - Score changes are copied to **every region**.
   - In each region, an **indexer** writes each player's new totals, not the change, into that region's sharded Redis sorted sets, one per board and window. It skips any update older than what it has.
   - The **Query API** serves the top 100 from a cache. It answers "my rank" by asking every shard how many players score higher.
3. **Watching live.**
   - Once a second, a **merger** in each region computes the top 100 of every board and window from the shards, refreshes the cache, and sends what changed to the region's **live gateways**.
   - When a connected player's own score changes, the gateway fetches their new rank and pushes it to them.

**Writing: report and count (home region)**

```mermaid
flowchart LR
    GS["Game servers"] -->|results| IN["Results API + Kafka"]
    IN --> RT["Router"]
    RT -->|per player, to home region| AG["Aggregator"]
    AG --> KV[("Score store")]
    AG -->|to every region| SC[["New totals"]]
```

**Reading: index and serve (every region)**

```mermaid
flowchart LR
    SC[["Kafka: new totals"]] --> IX["Indexer"]
    IX --> RS[("Redis: 32 sorted-set shards")]
    MG["Merger: top 100 every second"] --> RS
    MG --> TC[("Top-100 cache and CDN")]
    MG --> LG["Live gateways"]
    LG -->|WebSocket| PL["Players"]
    PL -->|REST| QA["Query API"]
    QA --> TC
    QA --> RS
```

### 4.1 Clients
- **Game servers** run in every region and talk to the Results API over mTLS. Each one holds a result until it gets a 202.
- **Player apps** (PC, console and mobile) reach the nearest region through geo-DNS. The top 100 is also served as JSON from a CDN with a 1 s TTL, and live updates use one WebSocket per viewer.

### 4.2 App Servers
- The **Results API** and **Query API** hold no state and sit behind Layer-7 load balancers.
- The **router** and **aggregator** are Flink jobs. Their state lives in RocksDB and is checkpointed every 30 s to object storage, which is copied to another region. Output doesn't wait for checkpoints, so the interval only sets how much is replayed after a crash.
- The **indexer** is a plain consumer that can be restarted at any time.
- There is **one merger per board and window in each region** (20 in all), and each holds a lease so that only one copy runs at a time.
- **Live gateways** hold only connections. A client that loses one reconnects to another.
- These are the only services. Each one owns a separate step of the pipeline, so each can scale and fail on its own.

### 4.3 Database

| Store | Key | Holds | Why |
|---|---|---|---|
| Kafka `match-results`, per region | `match_id` | Every accepted result, kept 7 days, then archived | The durable record of what happened, and the input for any replay |
| Kafka `score-changes`, in the region where the match was reported | (home region, `player_id`) | Each player's change from each match | Each home writer reads its players' changes from every region, in order per player. The input survives if the home region fails (6.3) |
| Score store (DynamoDB or Cassandra) | (season, player) | Season total; the current hour, day and week totals with their window IDs; version; score-reached times; last match counted | **The source of truth for scores.** Only the home region writes it |
| Kafka `new-totals`, compacted, copied to every region | (season, player) | Each player's latest totals for every window, and the version | Every region can rebuild its leaderboards from it |
| Redis sorted sets, per region | `lb:{period}:{board}:{shard}`, where period is `s12`, `w2026-48`, `d2026-11-27` or `h2026-11-27T21` | Each player, scored by total and tie-break. Closed windows expire by TTL | Updates and rank counts cost O(log N). Rebuildable, so not a source of truth |
| Object storage | season, date | Archived results, and the final standings of every closed window | Cheap and permanent, for audits and rebuilds |

- **Ties:** the stored sort value is the score × 2^23 plus (2^23 − 1 − seconds into the window when that score was reached). So an earlier achiever ranks higher, and the value still fits a 64-bit float exactly. The longest window, a 90-day season, is 7.8M seconds, which fits in 23 bits.
- **Sharding:** players are spread across the 32 Redis shards by a hash of their ID. All 8 of a player's entries land on the same shard, so one script checks the version and updates them together. Score-range shards would be hot, because most players sit near the middle.
- **Schema evolution:** events carry a schema version in a registry, so old and new jobs can read each other's data.

### 4.4 Cache
- **What's cached:** the top 100 of each board and window: 5 boards × 4 windows × 100 entries, about 100 KB.
- **How it's filled:** the merger rewrites it every second (write-through), so readers never miss. The CDN copy has a 1 s TTL.
- **Why Redis:** the cache sits next to the shards the merger already reads. "My rank" is personal and costs only milliseconds, so it isn't cached.

---

## 5. Deep Dives

**How each non-functional requirement is met**

| Requirement (target) | How it's achieved | Where | Proved by |
|---|---|---|---|
| Freshness (own score and rank in 1 s at home; every live view in 3 s) | A streaming pipeline with no batch step: Kafka, then Flink emitting as soon as it counts, then local Redis. The top 100 refreshes every second | 4, 5.2 | End-to-end lag per region at 120K updates/s (5.1) |
| Read latency (50 ms p99) | Every region serves from its own copy. The top 100 is cached; ranks are 32 parallel O(log N) counts | 4.4, 5.2 | Load test: 30K top-100 and 30K rank reads/s (5.1) |
| Scale (120K updates/s, 200M players, 4 windows) | Kafka and Flink partitioned by player; 32 Redis shards per region; tumbling windows add no expiry writes; live fan-out once a second | 2, 5.2, 7 | Burst load test; the 10× plan (7) |
| Consistency (once only, never backward, converge) | One writer per player skips repeated matches; regions store totals, not increments, with a version check | 5.2, 6.3 | Duplicate, reorder and failover tests (5.1, 6.3) |
| Availability and durability (99.99% reads; no lost results) | A 202 only after a 3-copy Kafka write; reads keep serving a stale copy during any outage; fenced, automatic failover of the writer | 5.2, 5.5, 6.3, 7 | Kill an AZ, a Redis shard, a region (6.3, 7) |
| Security and fair play | mTLS and signed results from our servers only; caps per match; layered abuse detection and correction events | 6.1, 6.4 | Rejected-result rate; review outcomes |
| Cost (under $0.30 per 1,000 daily players a month) | Push only boards that are on screen; regional boards only in their own region; provisioned capacity; compressed top 100 | 6.6 | Monthly cost per line item, per 1,000 daily players |

#### Freshness: own score and rank in 1 s at home, every live view in 3 s
- **Nothing waits for a batch.** Every hop is a consumer that handles each record as it arrives: Kafka, the Flink router, the Flink aggregator, the indexer, then Redis.
- **The settings that matter:**
  - Flink's network buffer timeout drops to 10 ms (its default is 100 ms).
  - Kafka producers batch for at most 5 ms.
  - The aggregator sends its output without waiting for a checkpoint (5.2).
  - Saving to the score store happens off this path.
- **The budget, hop by hop, at p99:**

| Step | Home region | Another region |
|---|---|---|
| The Results API appends the result to Kafka in 3 AZs | 20 ms | 20 ms |
| The router splits it and tags each player's home region | 50 ms | 50 ms |
| The aggregator skips repeats, adds, and publishes new totals | 100 ms | 100 ms |
| `new-totals` is copied to the other regions | none | 1,000 ms |
| The indexer applies the totals to Redis | 30 ms | 30 ms |
| **The player's own score and rank can be read** | **200 ms** | **1.2 s** |
| The gateway fetches the new rank and pushes it | 100 ms | none |
| **The player sees their new rank** | **300 ms** | none |
| The merger's next run (up to 1 s), then the push | 1.1 s | 1.1 s |
| **The top 100 on screen reflects the match** | **1.3 s** | **2.3 s** |

- **Reading the budget:**
  - Adding up per-hop p99s overstates the true p99, so these are ceilings.
  - The two big items are the copy between regions and the merger's 1 s interval. If the 3 s target slips, halve the merge interval first. It only costs about 640 more range reads a second per region.
  - A traveling player adds about 150 ms, because their home region reads the change across regions.
- **Under overload, it degrades rather than fails.** Kafka absorbs a backlog, so results arrive late but nothing is lost. Every response carries `as_of`, so the app can show how stale it is. An alert fires when any hop lags by more than 2 s.
- **Proved by:** the synthetic player in each region (6.5), which measures the real end-to-end p99, plus consumer lag per hop and the 120K/s load test.

#### Read latency: 50 ms at p99, measured at the nearest region
- **No read crosses an ocean.** Geo-DNS sends each player to the nearest region, which answers entirely from its own Redis and cache.
- **Top 100:** the merger has already sorted it, so a read is a CDN hit or one Redis `GET`, about 1 ms on the server. The CDN serves most of these reads.
- **My rank:**
  1. One read on my shard gets my score.
  2. 32 parallel `ZCOUNT` calls count the players above that score, each O(log N) and tens of microseconds on the server.
  3. The answers are added up.
  - Total: about 10 ms.
- **Around me:** each shard returns the 5 players just above and just below my score, and the nearest 5 on each side of the 320 candidates are kept.
- **Fan-out tails:** with 32 parallel calls, a request's p99 is roughly each shard's 99.97th percentile. To keep that tail short:
  - a shard that hasn't answered in 5 ms is also asked through its replica, which adds only a few percent of load;
  - Redis persistence is off, because the boards are rebuildable, so no snapshot pause ever lands on a read;
  - no slow commands run on the shards.
- **Protecting the read path:**
  - Each player's rank is cached for 1 s.
  - Lookups are rate limited per player and per IP.
  - Under overload, ranks below the top 100,000 come from a score histogram as a percentile, in O(1). The indexer keeps that histogram on each shard: a count of players per score band.
- **Proved by:** a load test of 30K top-100 reads and 30K rank lookups a second, with p99 measured at the API, plus latency histograms per shard.

#### Scale: 120K updates/s, 200M players, 4 windows, 2M viewers
- **Everything is partitioned by player.** Kafka partitions, Flink state and Redis shards all split the same way, so capacity grows by adding partitions and shards. There is no global lock and no hot key on the write path, because one player plays one match at a time.
- **Kafka:** 120K changes a second at about 200 B each is only 24 MB/s. Each topic has 256 partitions, so Flink can grow to 256 parallel tasks without repartitioning.
- **Flink:** 64 aggregator tasks each handle about 2K changes a second and hold about 1.75 GB of the 112 GB of repeat-match state, in RocksDB on local SSD. Flink rescales from a savepoint in about a minute, triggered by consumer lag.
- **Redis:** during events, 32 shards each take about 30K writes a second, a third of the 100K planning number, and hold about 3.5 GB each.
- **Live fan-out:** 2M sockets at 100K per gateway means 20 gateways. Each board's update is built once per second and the same bytes go to every viewer, so a gateway does about 100K cheap socket writes a second.
- **Hot reads:** the top 100 is the only hot key. The CDN with an origin shield collapses its reads to about 20 fetches a second per region, one per board and window.
- **Proved by:** a burst test at twice the last event's peak (6.5), and the 10× plan (7).

#### Consistency: counted once, never backward, and every region converges
- **Counted once:**
  - A game server may retry, and the API may append the same result twice. The aggregator remembers each player's counted match IDs for 7 days (about 112 GB in RocksDB) and skips repeats.
  - The API rejects results older than 7 days, so that memory covers every possible retry.
  - After a crash, Flink restores its state and its Kafka offsets together from the same checkpoint. The replay recomputes the same totals, and repeating them is harmless.
- **Never backward:**
  - One writer per player puts all of that player's changes in one order, and each change raises the version.
  - Every sink applies a total only if its version is newer. In Redis, a script compares against a small per-player version record on the same shard. In the score store, a conditional write requires the stored version to be lower.
  - Versions start with the epoch (epoch × 2^32 plus a counter), so a replaced writer can't win either (6.3).
- **Every region converges:**
  - "Keep the highest version" gives the same result in any order and with any duplicates. Every region applies the same records from `new-totals`, so once they all arrive, the boards are identical.
  - Ties break by the time the score was reached, then by player ID, which is the same everywhere.
- **Staleness is bounded and visible:** at most 3 s at p99 normally, and every read returns `as_of`.
- **Proved by:**
  - a fuzz test that shuffles and duplicates `new-totals` and checks that the regions end up identical;
  - the retry and crash tests (5.1);
  - hourly reconciliation in production (6.5).

#### Availability and durability: 99.99% reads, and no accepted result is lost
- **Durability starts at the 202.**
  - The API answers only after Kafka has the result on every in-sync copy, and on at least 2 of 3 copies in different AZs. Unclean leader election is off, so an acknowledged write survives losing an AZ.
  - Game servers keep each result until they get a 202, and retry with the same match ID, so a failure before the 202 is covered too.
- **Everything after Kafka can be derived again.** Kafka keeps 7 days, and the archive in object storage keeps everything after that. The score store and Redis can both be rebuilt from them. The recovery point is zero within a region; a region lost for good may lose seconds (6.3).
- **99.99% allows about 4.3 minutes of downtime a month,** so the read path has no cross-region dependency:
  - Each region answers from its own Redis and cache. If a region goes down, geo-DNS moves its players to the next nearest one: slower, but up.
  - Each Redis shard has a replica in another AZ that takes over in seconds.
  - The Query API holds no state and runs in every AZ.
  - The cache is rewritten every second, so readers never miss.
- **Degrade before failing:**
  - If a shard is down, a rank is the sum of the other 31 plus an estimate from the score histogram, flagged as approximate.
  - If the merger dies, readers keep the last top 100 until its lease moves, within seconds.
  - If the write path stops, reads continue with an older `as_of`.
- **Proved by:** quarterly drills that kill an AZ, a shard and a region (6.5), measuring the read error rate and confirming that no acknowledged result is missing.

#### Security and fair play: only our servers write, and abuse is caught and undone
- **Who can write:**
  - Only game servers, over mTLS with short-lived certificates per server. Each result body is also signed, so a proxy can't alter it.
  - A server may only report matches the matchmaker assigned to it.
- **What is accepted:** the roster and duration must match the matchmaker's record, points stay under the per-match cap, and `ended_at` is clamped to a sane range (6.4).
- **Who can read:**
  - Players need a token, and `/me` always means the token's owner.
  - WebSockets authenticate when they connect, and again when the token expires.
  - Reads are rate limited per player and per IP.
- **Abuse that passes every check** goes through layered detection, from inline to human review. Confirmed abuse is undone with correction events through the normal pipeline (6.1).
- **Audit and privacy:**
  - Every result is archived with its `server_id` and build.
  - Public boards show only display names.
  - A deleted player is removed everywhere by a tombstone.
- **Proved by:** the rejected-result rate, review outcomes, and regular penetration tests of the results API.

#### Cost: under $0.30 a month per 1,000 daily players
- **Price every line, then cut the ones that dominate.** The biggest is live updates sent to players who aren't looking at a board, not the database (6.6).
- **The levers:**
  - Push only boards that are on screen, and build each update once.
  - Keep regional boards only in their own region.
  - Use Valkey with reserved nodes for Redis.
  - Use provisioned capacity for the score store.
  - Serve a compressed top 20 at the CDN.
- **Proved by:** a monthly cost report per line item, per 1,000 daily players.

### 5.1 Test Cases
- **The same result posted twice**, or replayed from Kafka after a crash, changes each score only once.
- **Score updates applied in random order** leave every region with the same final leaderboard. This is a fuzz test that shuffles versions.
- **Killing the aggregator mid-batch** restores it from its checkpoint, with nothing counted twice or lost.
- **Rebuilding a region's Redis** from the `new-totals` topic while live updates continue ends in exactly what the score store holds.
- **Ties** are ranked by who reached the score first.
- **Window boundaries:** a match that ends at 20:59:58 and arrives at 21:00:03 counts in the 20:00 hour. One that arrives after the 10-minute grace period skips that hour, but still counts toward the day, week and season.
- **Load:** 120K updates/s with freshness under 3 s at p99, and 30K top-100 reads plus 30K rank lookups a second at p99 under 50 ms.

### 5.2 Core Component Breakdown & Data Flow

**Counting each result exactly once**

```mermaid
sequenceDiagram
    participant GS as Game server
    participant API as Results API
    participant K as Kafka
    participant AG as Aggregator (home region)
    participant R as Redis (every region)
    GS->>API: POST result for match m88
    API->>K: append, 3 copies
    K-->>API: stored
    API--xGS: 202 lost on the network
    GS->>API: retry match m88
    API->>K: append again
    API-->>GS: 202
    K->>AG: m88 for player p1, twice
    AG->>AG: first copy: add 25, version 41. Second copy: m88 already counted, skip
    AG->>R: p1 total 1525, version 41
    R->>R: apply only if version 41 is newer
```

- **Retries are allowed, double counting isn't.** The aggregator keeps the match IDs it has counted for each player over the last 7 days. That's about 112 GB in total, held in RocksDB on disk. A repeat is skipped. A result older than 7 days is rejected by the API, so the window is enough.
- **Regions receive totals, not changes.** Adding a change twice would count it twice, but writing "p1's total is 1525" twice is harmless. Each update carries a version, and a small Redis script applies it only if it's newer than what's stored, so updates arriving out of order can't move a score backward.
- **Low latency without waiting for checkpoints.** The aggregator's state is exactly-once through its checkpoints. Its output, though, is sent immediately rather than held until the next checkpoint. After a crash, it may send the same totals again, which is harmless for the reason above. This keeps freshness under a second.
- **No dual-write gap.** The score store and the `new-totals` topic are both written from the same state, with the same version. Both writes are safe to repeat, so a replay brings them back into agreement.

**Reading ranks across 32 shards**
- **Top 100:** the merger reads each shard's top 100 and keeps the best 100 of those 3,200 every second.
- **My rank:** all 32 shards are asked, in parallel, how many players score higher (`ZCOUNT`), and the answers are added up. That's 32 small O(log N) operations, a few milliseconds in total.
- **Around me:** each shard returns its 5 players just above and just below my score, and the closest 5 on each side are kept.

**Live updates:** the merger publishes only what changed in the top 100, at most once a second, and each region's gateways fan it out to players who have that board on screen. A player's own new rank is pushed only when their own score changes. Rank shifts caused by other players appear when they reopen the screen, or every 30 s.

**Partitioning:** results are keyed by match, while changes, totals and aggregator state are keyed by player. Redis is keyed by a hash of the player ID. No partition key is hot, because no single player or match produces a burst. When shards are added, the boards are rebuilt from `new-totals` into the new layout, and reads switch over once it has caught up.

**Hourly, daily and weekly boards: tumbling vs. sliding windows**

A window is the time range a board counts points over. The season is the longest window; the hourly, daily and weekly boards are shorter ones. Windows come in two kinds:
- **Tumbling windows** are fixed, back-to-back periods that reset at a set time, like "today, since 00:00 UTC". Each result falls into exactly one window of each size.
- **Sliding windows** move with the clock, like "the last 24 hours". Old points have to be subtracted as they age out.

| | Tumbling (what we build) | Sliding ("the last 24 hours") |
|---|---|---|
| What players see | A race that resets at a known time and has a clear winner | A "trending now" list that never resets or ends |
| State per player | One counter per window size | One counter per time bucket, for example 24 hourly buckets |
| Extra writes | None. A new window just starts a new Redis key | A subtract each time a bucket ages out: about 15M an hour at peak, or 4K/s |
| Accuracy | Exact | Covers 24 to 25 hours, because it moves an hour at a time |
| Final standings | Yes, at the end plus a grace period, like the season (6.2) | None |

**How the tumbling boards work:**
1. **A result belongs to the window in which its match ended, not when it arrived.** The aggregator works out the hour, day and week from `ended_at`, adds the change to those three totals and to the season, and sends all four with one version.
2. **Each window is its own sorted set**, such as `lb:d2026-11-27:global:{shard}`. At 00:00 UTC, new results start going to a new key, so nothing has to be wiped.
3. **Late results get a 10-minute grace period.** The aggregator keeps the old window's counter open until 10 minutes after it ends. A result that arrives later skips the closed window, but still counts toward the longer windows that are still open, and the season.
4. **Closing a window:** once every region has reported all its results up to the end plus grace (the same rule as 6.2), and the local indexer has caught up, the merger saves the final top 1,000 to object storage for "yesterday's winners" and rewards. The full board then expires by TTL.

**If the product asks for sliding windows:**
- **Don't use Flink's built-in sliding windows with a 1-minute step.** They copy each result into every overlapping window: 1,440 copies for 24 hours, and 10,080 for 7 days.
- **Use time buckets instead** (a "hopping" window). The aggregator keeps hourly buckets per player and sets a timer to subtract each bucket when it turns 24 hours old. It then sends the new total with a new version, so nothing downstream changes.

### 5.3 Edge Cases
- **A late result,** up to 7 days old, still counts. Anything older is rejected with 410 and logged.
- **The same match ID with different results** is a bug or an attack. The API returns 409, and the aggregator holds the match for review.
- **A traveling player** plays in EU but has a home in NA. Their change makes one extra hop to NA, adding about 150 ms, and still lands within the 3 s target.
- **A score can't go below 0,** in any window. The aggregator applies the floor, so every region receives the same totals.
- **A new window starts empty.** Just after 00:00 UTC, the daily board has few players, so the app shows yesterday's final top 100 next to it.
- **Deleting a player** (for example, a GDPR request) writes a tombstone to `new-totals`, which removes them from every region's boards.

### 5.4 Cache
- **Invalidation:** none is needed. The merger overwrites the top 100 every second, and the CDN copy expires after 1 s.
- **Stampede:** none can happen, because readers never fill the cache. If the merger dies, its lease passes to another within a few seconds, and readers keep getting the last top 100 meanwhile.
- **Cold start:** a new region fills its top 100 within a second of its boards being rebuilt.

### 5.5 CAP Theorem

| Operation | During a partition between regions |
|---|---|
| Reporting a result | **Available.** Any region accepts and stores it; it's counted when the home region is reachable |
| Updating a player's score | **Consistent.** Only the home region writes it. If the home region is unreachable, updates wait about 2 minutes for a fenced failover rather than risk two writers (6.3) |
| Reading a leaderboard or rank | **Available, with bounded staleness.** Each region serves its own copy and reports `as_of`. Copies converge once the link heals |
| Closing a season | **Consistent.** Final standings wait until every region has reported in (6.2) |

### 5.6 Trade-offs

| Choice | Instead of | What we gave up |
|---|---|---|
| One writer per player, in their home region | Counters merged across regions | An extra hop for traveling players, and a pause in their score updates if their home region is down |
| Writing totals with versions | Adding increments (`ZINCRBY`) | Every update must carry a version, but repeats and reordering become harmless |
| Sorted sets sharded by player hash | Shards by score range | A rank needs answers from all 32 shards |
| Tumbling hourly, daily and weekly windows | Sliding "last 24 hours" windows | Boards reset all at once, so a player who peaks at 23:50 starts over at midnight. In return, there are no expiry writes, scores are exact, and every window has a clear winner |
| A full read copy in every region | One global primary | 4× the memory and index writes, and ranks that agree only after a few seconds |
| Pushing the top 100 once a second | Pushing every change | Up to 1 s of extra delay, in exchange for a capped fan-out |
| An exact rank for everyone | An approximate percentile for low ranks | The cost of 32-way rank lookups; revisit at 10× (section 7) |

---

## 6. Staff+ Deep Dives

These are hints for going past a working design. Pick the two or three topics the interviewer leans toward and expand from the cues.

### 6.1 Abuse, fraud and fair play
**Protects:** security and fair play.
- **The hard abuse looks valid:** a modified server, win trading, boosting, bots. Each result passes every check, so look for patterns across matches.
- **Cheapest checks first:** inline on every result (signature, matchmaker record, points cap), then streaming (repeated pairs, very short matches), then a daily graph scan for rings, then human review for the top 1,000.
- **Act in steps:** hide from the public top 1,000 and hold rewards. Fix scores with correction events, never manual edits.
- **Side doors:** short-lived server certificates (revoke, then replay the archive), moderated display names, and rate-limited rank lookups, since each one hits 32 shards.

### 6.2 Features with distributed consequences
**Protects:** consistency.
- **Season end:** no ranked match starts in the last 30 minutes. Standings freeze once every region reports past the end plus 10 minutes, and rewards pay once per (season, player).
- **A cheater caught late:** claw back the reward and pay the next player, keyed so that it pays once.
- **A scoring-rule change:** replay the archive into a `v2` board, run it beside `v1`, diff the two, switch reads, and keep `v1` for rollback. Never rewrite scores in place.

### 6.3 Rebuilding state vs. safely taking over ownership
**Protects:** consistency and durability.
- **Rebuilding is easy:** replay the compacted `new-totals` topics, and the versions make the order irrelevant. Add snapshots only if a rebuild is measured to be too slow.
- **Two writers is the danger.** Put the epoch in every version (epoch × 2^32 plus a counter), and make every sink reject lower versions.
- **The compaction trap:** Kafka keeps the last record written, not the highest version, so each writer publishes to its own topic.
- **Input must outlive the writer:** changes stay in the region where the match was reported, and the checkpoint keeps an offset per source region.
- **Takeover order:** unreachable for 2 minutes, raise the epoch (compare-and-swap in etcd), restore the checkpoint, replay, then publish. Failover is automatic; failback is manual.

### 6.4 Corner cases
**Protects:** consistency.
- **A game server's clock is off:** clamp `ended_at` to the last 7 days and at most 5 s ahead.
- **The floor at 0 meets a correction:** the score is the running total in the order changes were applied; corrections never rewrite history.
- **Exact ties:** Redis falls back to player ID, which is the same in every region.
- **The score ceiling:** the tie-break leaves room for scores up to 2^30 (about 1.07B); the per-match cap keeps seasons far below that.
- **A player moves home region:** the old writer publishes a final total and forwards stragglers; the new writer continues with a higher version.
- **My score drops after switching regions:** the client sends the last version it saw, and the app shows "updating" instead of an older score.
- **Account deletion:** a tombstone removes the player everywhere; archives use a pseudonymous ID whose key is destroyed.

### 6.5 Production readiness
**Protects:** availability and freshness.
- **SLOs with error budgets:** alert on how fast the budget burns, not on blips.
- **A synthetic player in every region** plays every 10 s, measuring real end-to-end freshness.
- **Hourly reconciliation** compares Redis, the score store and the aggregator for a sample of players.
- **A bad server build:** block it at the API, replay its matches with the fix, and publish corrections.
- **Kill switches:** freeze the boards, turn off push (clients poll every 30 s), and answer low ranks as percentiles under load.
- **Safe change:** shadow the new aggregator and diff, roll out by canary region, launch dark first, and drill a region failover every quarter.

### 6.6 Cost (COGS)
**Protects:** cost.
- **Price it:** about $122K a month at list prices, or $1.20 per 1,000 daily players, before compute.
- **The biggest line is bytes pushed to players who aren't looking** (about $52K). Push only boards that are on screen, built and compressed once: about $2K.
- **Redis is sized by writes, not memory** (about $41K). Keep regional boards only in their own region, switch to Valkey, and reserve nodes: about $14K. Load-test pipelining before buying more.
- **Smaller wins:** provisioned capacity for the score store ($19K to $8K), and the top 20 rows, Brotli-compressed, at the CDN ($10K to $1K).
- **Result:** about $25K a month, or $0.25 per 1,000 daily players. Turned down: dropping Redis replicas, which would hurt 99.99% reads.

---

## 7. Bottlenecks & Fault Tolerance

**At 10 times the traffic** (1.2M updates/s during events), the bottlenecks arrive in this order:
1. **Redis index writes** come first, because every region applies 5 writes for every update. Grow to 128 shards per region, with regional boards kept only in their own region (6.6), which brings each shard to about 50K writes/s.
2. **Rank lookups** come next, because each one asks every shard. Below the top 100,000, answer from a score histogram (players per score band) as an approximate percentile, in O(1).
3. **The aggregator and the live fan-out** both scale out: add Flink parallelism and gateways, and stretch the push interval to 2 s during spikes.

| Failure | Impact | Response |
|---|---|---|
| A Results API instance dies | In-flight requests fail | The load balancer reroutes, and game servers retry with the same match ID |
| A Kafka broker or AZ dies | None | 3 copies across AZs, and writes wait for all of them |
| An aggregator task dies | Scores lag a few seconds | Restore from the checkpoint and replay; repeats are skipped |
| A Redis shard dies | Part of the ranking is briefly unavailable | Promote its replica, or rebuild it from `new-totals` |
| A region goes down | Its players' scores pause | Other regions keep serving; changes wait in Kafka; a fenced failover follows (6.3) |
| Regions are cut off from each other | Their boards briefly disagree | Each serves its own copy, and they converge when the link heals |
| The score store slows down | Score saves lag | Kafka absorbs the backlog, the aggregator backs off, and Redis keeps serving |

**Security:** results are accepted only over mTLS with signed bodies; reads require a token and are rate limited; and deleted players are removed everywhere.
**Monitoring:** end-to-end freshness per region, consumer lag, writes per shard, top-100 push delay, skipped repeat results, and rejected results.
**Rollout:** a canary region first, then the others, with automatic rollback (6.5).

**Recap:** one writer per player turns retries into harmless repeats. Totals with versions make every region converge, and sharded sorted sets answer ranks in milliseconds. **The main bottleneck** is index writes, because every region applies every update. **The main trade-off** is that ranks may lag by up to 3 s, in exchange for local, fast reads everywhere.

---

## Appendix: Interview Delivery

- **Opening:** "Match results arrive from everywhere at up to 120K a second, and every player wants their rank within seconds. The hard parts are counting each result exactly once, ranking 200M players fast, and keeping four regions in agreement. What's a score, which boards and time windows do we need, and how fresh is fresh enough?"
- **Push back:** "An exact rank for the 150-millionth player is expensive and nobody needs it. I'd show exact ranks for the top 100,000 and a percentile below that." And: "Real-time here means within a few seconds; pushing every single change would cost far more than players would notice."
- **Likely follow-ups:**
  - *A game server retries after a timeout?* The aggregator remembers the match IDs it has counted for each player, so the retry is skipped.
  - *Updates arrive out of order in another region?* Each carries a version, and Redis applies only newer ones.
  - *A whole region goes down?* Reads continue elsewhere, and its players' updates wait about 2 minutes until another region takes over automatically with a higher epoch (6.3).
  - *Why not one global database?* Every read would cross an ocean, and one region's outage would stop the whole game.
  - *How do you rank across shards?* Add up each shard's count of higher scores, in parallel.
  - *Why does the daily board reset at midnight instead of showing the last 24 hours?* A reset gives a fair race with a clear winner and costs one counter per player. A rolling 24 hours needs hourly buckets, plus a subtract as each one ages out (5.2).
- **References:** Redis documents sorted sets as the standard structure for leaderboards. Apache Flink documents exactly-once state through checkpoints, and tumbling and sliding windows with watermarks for late events. Kafka's log compaction keeps the latest value for each key, which is what makes the boards rebuildable. Hello Interview's Top-K breakdown weighs the same tumbling-versus-sliding trade-off for video views.
- **Questions for the team:** How do players perceive rank delays today? Have you had to roll back boosted accounts, and how did you do it? What does live push cost you per player today?
- **Level:** this answer targets Staff. It goes beyond Senior in single-writer ownership with fenced, automatic failover (6.3), in finalizing a season and changing scoring rules across regions (6.2), and in pricing the system and cutting its cost by about 80% (6.6).
