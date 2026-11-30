# Designing an Online Game Leaderboard

> A game backend pushes match results into this service. After every match it computes each player's new season rating, updates the rankings within a few seconds, and lets players see where they stand globally and among their friends. The scale is 500M daily players and 500M score updates a day: about 6K writes a second on average, 50K after tournaments and daily resets, and 120K reads a second at peak. The central idea is to **keep every hot path small**. Kafka absorbs write bursts. One conditional write per player makes each result count exactly once. The global rank comes from **a count of players at each rating**: 10,001 numbers instead of a 500M-entry ordered index. Rankings may lag by a few seconds, and that trade is made on purpose. All numbers below are assumptions unless the problem gave them.

---

## 1. Clarify the Requirements

**Questions I'd ask, with the answers I'll assume:**

| Question | Assumption |
|---|---|
| What is a season rating? | A whole number from 0 to 10,000. Each match moves it up or down, based on placement and the lobby's average rating |
| What does a result contain? | The match ID, end time, lobby rating, and each player's placement and **rating at match start**, stamped by the matchmaker. So each player's change is fixed when the match ends |
| Who is ranked? | Anyone who played a ranked match this season: up to 500M players by season end |
| Do ties need a strict order? | No. Equal ratings share a rank (1, 2, 2, 4). The top list shows whoever reached the rating first, first |
| How big are friend lists? | Mutual friends from the social service: about 100 on average, capped at 8,000 |
| Where are players? | Worldwide. The 200 ms target is measured at the API in the player's nearest region |
| Do screens update live? | No. A board refreshes when it's opened or pulled down; "fresh" means its data is at most 5 s old |

### Functional Requirements (top 3)
1. Game servers should be able to **submit match results**, so that each player's season rating changes **exactly once** per match.
2. Players should be able to **see the global ladder**: the top players, plus their own rating and **exact global rank**.
3. Players should be able to **see a friends leaderboard**: their friends ranked by season rating, with their own position.

### Non-Functional Requirements

| Requirement | Target |
|---|---|
| Freshness | Every view reflects a match within 5 s at p99 of its result reaching us |
| Read latency | The top list, "my rank" and the friends board answer within 200 ms at p99, measured at the API in the nearest region |
| Scale | 500M daily players and 500M ranked players; 5.8K updates/s on average, 50K/s at peak; 120K reads/s at peak |
| Durability and availability | An accepted result is never lost, even mid-burst. Reads are available 99.95% of the time, stale rather than down |
| Consistency | Each result counts exactly once, and no copy ever goes back to an older rating. Rankings may lag by up to 5 s; a global rank is exact as of a snapshot at most about 1 s old |
| Security and fair play | Only our game servers submit results, impossible rating changes are rejected, and boosted accounts are caught and corrected |
| Cost | Under $0.10 a month per 1,000 daily players, growing with matches played, not with friend counts |

Sections 5 and 6 show how each of these is met, using these exact names.

### Scope
- **In scope:** ingesting results, season ratings, the global ladder (top 1,000 and my rank), friends boards, and season rollover.
- **Out of scope:** matchmaking, the rating formula itself, managing the friend graph (the social service owns it), live push, and hourly, daily or weekly boards (5.2 shows how they'd fit).
- **What shapes the design most:** surviving 50K/s bursts without losing a result, an exact rank over 500M players, idempotent ingestion, and friends boards that range from 15 to 8,000 friends.
- **Scoping decision:** "I'll design the write path first, since a lost or double-counted result can't be fixed later. Then the global rank, then friends boards. I'll push back on one thing up front: we don't need a perfectly consistent global ranking after every write. A few seconds of lag is what makes this cheap."

---

## 2. Estimation & Scale (Read vs. Write Heavy)

I'll only work out numbers that change a decision.

| Quantity | Math | Result | Decision |
|---|---|---|---|
| Score updates | 500M a day ÷ 86,400 | 5.8K/s on average; 50K/s at peak (8.6×) | Size the workers for the peak, and put a durable log in front, so a bigger burst waits instead of failing |
| Match posts | 500M updates ÷ 10 players per match | 50M matches a day; 5K posts/s at peak | A small, stateless results API |
| Ingest log | 50K/s × 300 B per player record | 15 MB/s at peak; 150 GB a day; 3.1 TB for 7 days × 3 copies | **Kafka** with 64 partitions: small for Kafka, and it gives replay |
| Ratings | 500M rows × 300 B | 150 GB, with 50K conditional writes/s at peak | **DynamoDB** keyed by player: one atomic conditional write per update |
| Rank by sorting | One sorted set: 500M × 120 B | 60 GB on one single-threaded node | Too big and too hot. **Count players at each rating instead: 10,001 counters, 40 KB** |
| Rating lookups | 500M entries × 90 B | 45 GB per copy | Redis, 8 shards of 5.6 GB in each region |
| Friends boards | Each region sized for half the 120K/s peak: 60K/s × 40% friends boards × 100 friends × 80% not cached | 1.9M rating lookups/s per region | 16 Redis nodes per region, about 120K lookups/s each |
| Friends by fan-out on write | 50K updates/s × 100 friends | 5M writes/s, and 8,000 writes for one update | Rejected: **read friends' ratings when a board is viewed** |

**Read vs. write:** at peak, 120K reads against 50K writes is only about 2.4 to 1. But each friends view reads about 100 ratings, so the backend is read-heavy. **Skew:** there are no hot writers, since a player plays one match at a time. The hot spots are the top list, which everyone reads, and the write bursts after tournaments and daily resets.

---

## 3. Core Entities & APIs

### 3.1 Core Entities (first draft)
- **Player**, with a friend list owned by the social service.
- **Match result**: the match ID, end time, lobby rating, and each player's placement and rating at start.
- **Season rating**: a player's rating, its version, and the match IDs applied recently.
- **Rating counts**: how many players hold each rating this season.
- **Rank snapshot**: the counts turned into "players above each rating", plus the top 1,000, rebuilt every second.

### 3.2 APIs

Game servers submit over REST with mTLS. Players read over REST. There's no WebSocket: boards refresh when opened.

```http
POST /v1/match-results                       (game servers only: mTLS and a signed body)
{"match_id": "m88", "season": "s12", "ended_at": "2026-11-29T21:40:05Z",
 "lobby_rating": 2310,
 "players": [{"player_id": "p1", "placement": 1, "rating_at_start": 2295},
             {"player_id": "p2", "placement": 2, "rating_at_start": 2340}]}
→ 202 {"match_id": "m88", "status": "accepted"}       durable in Kafka; ranked within 5 s
→ 403 if this server didn't host the match;  410 if the match ended over 24 h ago

GET /v1/leaderboards/global?season=s12&offset=0&limit=100     (offset + limit ≤ 1,000)
→ 200 {"as_of": "2026-11-29T21:40:07Z", "total_ranked": 412000000,
       "entries": [{"rank": 1, "player_id": "p9", "name": "Zed", "rating": 9120}, ...]}

GET /v1/leaderboards/global/me?season=s12
→ 200 {"rating": 2320, "rank": 48213917, "top_percent": 11.7,
       "as_of": "2026-11-29T21:40:07Z"}
→ 404 if the player hasn't played a ranked match this season

GET /v1/leaderboards/friends?season=s12&limit=50
→ 200 {"as_of": "2026-11-29T21:40:06Z",
       "me": {"rank": 3, "rating": 2320, "global_rank": 48213917},
       "entries": [{"rank": 1, "player_id": "f7", "rating": 2810,
                    "global_rank": 1290042}, ...]}
```

- **Idempotent by match ID.** A game server can resend a result any number of times; each player's rating still changes once.
- **202 means durable, not yet ranked.** The result is on three Kafka replicas, and it shows in the rankings within 5 s.
- **Identity comes from credentials, never the body.** Game servers prove who they are with mTLS, and players with a token. `me` is always the caller, and a friends board is only ever the caller's own.
- **Responses carry `as_of` and an ETag,** so a refresh that finds nothing new gets a 304.

---

## 4. High-Level Design

**v1, the simplest version:** game servers write straight to one Postgres table, `ratings(player_id, rating)`, with an index on rating. The top list is `ORDER BY rating DESC LIMIT 100`. My rank is `COUNT(*) WHERE rating > mine`. A friends board is `WHERE player_id IN (friends) ORDER BY rating`.

**Where v1 breaks:**
- `COUNT(*)` walks every entry above me: about 250M index entries for a median player, so seconds per query.
- 50K updates a second on a 500M-row indexed table is far beyond one primary. Bursts time out, and timed-out results get dropped or retried.
- A retry that lands twice counts the match twice.
- `IN` with 8,000 IDs is a heavy query, and everyone runs it against the same primary.

**v2, built one requirement at a time:**
1. **Submitting results.**
   - The **results API** checks the server's certificate and the matchmaker's record. It then appends **one record per player** to Kafka, keyed by player ID, in one transaction, and only then returns 202. A burst now waits in Kafka instead of failing.
   - **Rating workers** consume Kafka. For each player record, a worker does **one conditional write to DynamoDB**: add the change and raise the version, but only if this match ID isn't already applied. A duplicate fails the condition and changes nothing.
   - The worker then runs a small **Redis script** with the new rating and version. If the version is newer, the script updates the player's entry and moves the player in their group's **rating counts**, in one atomic step.
2. **Seeing the global ladder.**
   - Players are spread over 256 groups. Every second, a **ranker** adds up the 256 groups' counts and turns them into "players above each rating". It also merges the groups' top sets into the top 1,000, and publishes both as one 65 KB **snapshot**.
   - Every **query API** server keeps the snapshot in memory. My rank is one Redis read for my rating plus one array lookup. The top list comes from memory, behind a CDN.
3. **Seeing a friends board.**
   - The query API gets my friend list from the social service (cached), reads each friend's rating from Redis in one pipelined batch, sorts them, and caches the board for 3 s.

**Writing: accept and count (primary region)**

```mermaid
flowchart LR
    GS["Game servers"] -->|match result| RA["Results API"]
    RA -->|one record per player| K[["Kafka: player-results"]]
    K --> W["Rating workers"]
    W -->|conditional write| DB[("DynamoDB: season ratings")]
    W -->|versioned script| RX[("Redis: entries, counts, top sets")]
```

**Reading: rank and serve (the ranker runs in the primary region; the rest in every region)**

```mermaid
flowchart LR
    RX[("Redis copy: entries, counts, top sets")] --> RK["Ranker, every 1 s"]
    RK --> SN[("Snapshot: counts above, top 1,000")]
    PL["Players"] -->|REST, CDN for top list| Q["Query API"]
    Q --> SN
    Q --> RX
    Q --> SOC["Social service: friend lists"]
```

### 4.1 Clients
- **Game servers** post results over mTLS. Each one keeps a 24-hour journal of the results it posted, and retries until it gets a 202.
- **Player apps** (PC, console and mobile) reach the nearest of 4 regions through geo-DNS. The top list is also served from a CDN with a 1 s TTL. Every response has an ETag, so an unchanged board costs a 304.

### 4.2 App Servers
- The **results API** and **query API** hold no state and sit behind Layer-7 load balancers.
- **Rating workers** are a Kafka consumer group in the primary region: 16 at peak, up to 64, one per partition. A worker owns its partitions but needs no lock, because the database condition stops a second writer.
- The **ranker** runs as two copies. Both publish valid snapshots, and readers keep the newest.
- **Writes run in one primary region; the other 3 regions serve reads from asynchronous copies.** That's the simplest layout that meets 200 ms worldwide, and the extra replication lag fits inside the 5 s budget.

### 4.3 Database

| Store | Key | Holds | Why |
|---|---|---|---|
| Kafka `player-results` | player ID | One record per player per match, kept 7 days, then archived | Absorbs bursts; replayable; ordered per player |
| DynamoDB `season_ratings`, a global table with a standby region | (season, player) | Rating, version, IDs of matches applied in the last 24 h, when the rating was reached | **The source of truth.** One conditional write per update |
| Redis entries `r:s12:{g}:p1` | player, in group g (1 of 256) | Rating, version, previous rating, time of the change | Ratings for "my rank" and friends boards |
| Redis counts `cnt:s12:{g}` | group | 10,001 counters, one per rating (40 KB) | Exact rank by counting |
| Redis top sets `top:s12:{g}` | group | Every player in the group at or above a floor rating | Names for the top 1,000 |
| Redis snapshot `snap:s12` | season | Players above each rating, the top 1,000, when it was built | Read by every query server once a second |
| Object storage | season, date | Archived results and final standings | Audits, rebuilds, and formula changes |

- **The counts never drift from the entries.** Both live in the same Redis slot (the `{g}` tag), and one script changes them together. So a group's counts are always exactly the ratings in its entries.
- **Rank:** a player's rank is 1 plus the number of players with a higher rating. Equal ratings share a rank.
- **Top-list order:** within a tie, the earlier achiever comes first. The top-set score is the rating × 2^23 plus (2^23 − 1 − seconds into the season when that rating was reached), which fits a 64-bit float exactly.
- **Sharding:** Kafka, DynamoDB and Redis are all keyed by player, so no key is hot. The 256 Redis groups are spread over 8 shards, 32 per shard.
- **Seasons:** every key carries the season, so a new season starts empty and the old one stays readable.

### 4.4 Cache
- **The snapshot** (65 KB) is rebuilt every second and held in every query server's memory, so no reader ever misses it.
- **The top list** sits at the CDN with a 1 s TTL.
- **Friends boards** are cached per viewer for 3 s. The viewer's own row is always read fresh and spliced in.
- **Friend lists** are cached per viewer for 60 s.
- **Why Redis for ratings:** reading friends' ratings from DynamoDB instead would cost about $200K a month (6.6). Redis holds all 500M ratings in 45 GB.

---

## 5. Deep Dives

**How each non-functional requirement is met**

| Requirement (target) | How it's achieved | Where | Proved by |
|---|---|---|---|
| Freshness (5 s at p99) | A streaming write path; the snapshot is rebuilt every second; short cache TTLs | 4, 5.2 | A synthetic player in each region (6.5) |
| Read latency (200 ms p99) | Each region reads its own copy; rank is an array lookup; a friends board is one pipelined batch | 4.4, 5.2 | Load test at 60K reads/s per region (5.1) |
| Scale (50K/s writes, 120K/s reads, 500M players) | Everything keyed by player; workers sized for the peak; Kafka holds anything above it | 2, 5.2, 7 | A burst test at twice the peak (5.1) |
| Durability and availability (no lost results; 99.95% reads) | 202 only after three Kafka copies; game-server journals; reads never cross regions | 5.2, 5.5, 7 | AZ, shard and region drills (6.3) |
| Consistency (once, never backward, exact as of a snapshot) | Conditional writes keyed by match ID; a versioned Redis script; counts change with entries | 5.2, 5.3 | Duplicate, reorder and replay tests (5.1); nightly recount (6.5) |
| Security and fair play | mTLS, signed results, matchmaker checks, capped changes, correction results | 6.1 | Rejected-result rate; review outcomes |
| Cost (under $0.10 per 1,000 daily players) | Friends on read, not fan-out; ratings read from Redis, not DynamoDB; a small snapshot | 6.6 | Monthly cost per 1,000 daily players |

#### Freshness: every view reflects a match within 5 s
- **Nothing waits for a batch.** A worker handles each record as it arrives: one conditional write, then one script.
- **The settings that matter:**
  - Kafka consumers wait at most 10 ms for data.
  - The ranker rebuilds the snapshot every second, and query servers check for a new one every 500 ms.
  - The CDN keeps the top list for 1 s, and friends boards are cached for 3 s.
- **The hops, at p99:**
  - The game server posts, and the API appends to Kafka across 3 AZs: 170 ms.
  - A worker picks the record up: 50 ms. The DynamoDB write and the Redis script: 35 ms.
  - The Redis copy reaches another region: 500 ms.
  - The next snapshot and its build: up to 1.1 s. Query servers load it: up to 0.5 s, or 1.0 s in another region, including its copy.
- **The totals:**

| View | Primary region | Other regions | Adds up as |
|---|---|---|---|
| Own rating | 0.3 s | 0.8 s | the hops to Redis, plus the copy |
| Global rank | 1.9 s | 2.4 s | own rating in the primary, plus the snapshot and loading it |
| Top list | 2.9 s | 3.4 s | global rank, plus the 1 s CDN TTL |
| Friends board | 3.3 s | 3.8 s | the friend's own rating, plus the 3 s board cache |

- **Reading the budget:**
  - Adding per-hop p99s overstates the true p99, so these are ceilings. The worst case leaves 1.2 s of margin.
  - The biggest items are caches we chose: the 3 s friends cache and the 1 s snapshot. If the target tightens, shrink those first.
- **Under a burst beyond capacity, freshness degrades but nothing is lost.** Results queue in Kafka. Every response carries `as_of`, so the app can show "updated 20 s ago". An alert fires when worker lag passes 2 s.
- **Proved by:** a synthetic player in each region that plays a fake match every 10 s and measures when its rank changes (6.5).

#### Read latency: 200 ms at p99 at the API in the nearest region
- **No read crosses an ocean.** Each region answers from its own Redis copy and its own snapshot.
- **The budget, at p99:**

| Step | Top list | My rank | Friends board |
|---|---|---|---|
| Token check | 1 ms | 1 ms | 1 ms |
| Friend list: 2 ms cached; 50 ms from the social service | none | none | 50 ms |
| Redis reads, pipelined to 8 shards | none | 3 ms | 15 ms for 100 friends; 40 ms for 8,000 |
| Snapshot lookup, sort and serialize | 2 ms | 1 ms | 5 ms |
| **Total** | **3 ms**, mostly served by the CDN | **5 ms** | **under 100 ms**, for 8,000 friends and an uncached friend list |

- **Fan-out tails:** a friends board waits on the slowest of 8 shards. A shard that hasn't answered in 10 ms is also asked through its replica. Redis copies don't write to disk, because they can be rebuilt (6.3), so no snapshot pause ever lands on a read.
- **Protecting the read path:** friends boards are rate limited per player. A viewer with 8,000 friends who refreshes every second still costs one build every 3 s.
- **Proved by:** a load test at 60K reads/s per region, 40% of them friends boards with the real spread of friend counts, measuring p99 at the API.

#### Scale: 50K/s writes, 120K/s reads, 500M players
- **Everything is keyed by player:** Kafka partitions, DynamoDB items and Redis groups. No lock or key is shared across players, so each layer grows by adding partitions or shards.
- **Kafka:** 15 MB/s at peak is small, and 64 partitions let the workers grow to 64.
- **Workers:** each handles about 4K results/s, with many writes in flight. 16 give 64K/s, 1.3× the peak. 64 give 256K/s to drain a backlog.
- **DynamoDB:** 50K conditional writes/s at peak, spread over 500M keys. Capacity is raised ahead of known tournaments and daily resets (6.5).
- **Redis:** each of the 8 shards takes about 6K scripts/s at peak. Reads run at about 120K lookups/s on each of 16 nodes per region.
- **The rank cost doesn't grow with players.** The ranker reads 256 × 40 KB = 10 MB a second, whether there are 5M players or 500M.
- **Proved by:** a 10-minute burst at 100K results/s, twice the peak. Nothing may be lost, and lag must stay under 5 s once workers scale out.

#### Durability and availability: no accepted result lost; reads 99.95%
- **Durability starts at the 202.** The API answers only after Kafka has the records on every in-sync replica, and on at least 2 of 3 AZs. Unclean leader election is off.
- **Game servers cover the time before the 202:** they journal each result for 24 hours and retry until it's acknowledged.
- **After Kafka, everything is derived or replayable.** DynamoDB is the source of truth for ratings. Redis can be rebuilt from it in about 8 minutes (6.3), and Kafka keeps 7 days.
- **99.95% allows about 22 minutes of downtime a month,** so the read path has no cross-region dependency:
  - Each region reads its own Redis copy, with two nodes per shard in different AZs.
  - The snapshot sits in every query server's memory, so rank and the top list keep working, just older, even if Redis or the ranker is down.
- **Degrade before failing:**
  - If the social service is down, friends boards use friend lists up to an hour old.
  - If a region's Redis shard is down, its ratings are read from another region's copy: slower, but still answering.
  - If the primary region is down, reads continue everywhere with older data, and writes fail over (6.3).
- **Proved by:** quarterly drills that kill an AZ, a Redis shard and the primary region, checking the read error rate and that no acknowledged result is missing.

#### Consistency: counted once, never backward, ranks exact as of a snapshot
- **Counted once:** the DynamoDB write adds the change only if the match ID isn't among the row's IDs from the last 24 hours, and records the ID in the same write. Results older than 24 hours are rejected at the API, so a retry is always caught.
- **Order doesn't matter:** each change is computed from the player's rating at match start, stamped by the matchmaker, not from the current rating. So two results can apply in either order and give the same total.
- **Never backward:** every copy carries the version DynamoDB returned. The Redis script ignores anything not newer, so a replay or a late message can't overwrite a newer rating.
- **The counts are exact:** a player's entry and their count change in the same script, in the same slot. Duplicates and replays are no-ops, so the counts always equal the entries.
- **Ranks are exact as of a snapshot** at most about 1 s old. My own rating is read fresh, and the rank adjusts for my own move since the snapshot (5.3).
- **Proved by:**
  - a fuzz test that duplicates, delays and shuffles results, then checks the final ratings and counts;
  - a test that sorts 1M test players and checks every rank;
  - the nightly recount (6.5).

#### Security and fair play: only our servers write, and abuse is caught and undone
- **Who can write:** only game servers, with short-lived certificates per server and signed bodies. A server may only report matches the matchmaker assigned to it.
- **What is accepted:** the roster and lobby rating must match the matchmaker's record, each change is capped, and `ended_at` must fall within the last 24 hours.
- **Who can read:** players need a token. A friends board is only the caller's own, and it respects blocks and privacy settings.
- **Abuse that passes every check** goes through layered detection, and is undone with correction results (6.1).
- **Proved by:** the rejected-result rate, review outcomes, and penetration tests of the results API.

#### Cost: under $0.10 a month per 1,000 daily players
- **Price every line, then cut the ones that dominate.** DynamoDB writes and their replica are about half the bill (6.6).
- **The choices that keep it low:** friends on read instead of fan-out; ratings read from Redis instead of DynamoDB; one 65 KB snapshot instead of a sorted index over 500M players.
- **Proved by:** a monthly cost report per 1,000 daily players.

### 5.1 Test Cases
- **The same result posted twice,** or replayed from Kafka, changes the rating once.
- **Two results for one player in reverse order** give the same rating as in order.
- **A worker killed between the DynamoDB write and the Redis script:** the redelivered record fails the condition, the worker re-sends the current version, and Redis catches up.
- **Replaying an hour of Kafka** changes no rating and no count.
- **Rank against a full sort:** for 1M test players with random ratings, every rank matches the rank from a full sort.
- **Friends boards** with 0, 15 and 8,000 friends, friends who haven't played this season, and ties.
- **Load:** 100K results/s for 10 minutes with nothing lost, and 60K reads/s per region with p99 under 200 ms.

### 5.2 Core Component Breakdown & Data Flow

**Counting each result exactly once**

```mermaid
sequenceDiagram
    participant GS as Game server
    participant API as Results API
    participant K as Kafka
    participant W as Rating worker
    participant DB as DynamoDB
    participant R as Redis group 17
    GS->>API: POST result m88
    API->>K: append for each player, 3 copies
    K-->>API: stored
    API--xGS: 202 lost on the network
    GS->>API: retry m88
    API->>K: append again
    API-->>GS: 202
    K->>W: m88 for p1, twice
    W->>DB: add 25 to p1 unless m88 is applied
    DB-->>W: now 2,320 at version 41
    W->>R: p1 is 2,320 at version 41
    R->>R: newer, so move one count from 2,295 to 2,320
    W->>DB: second copy, same write
    DB-->>W: refused, m88 is applied, current is version 41
    W->>R: p1 is 2,320 at version 41
    R->>R: not newer, no change
```

- **One write is the whole commit.** The DynamoDB update adds the change, raises the version and records the match ID in one conditional write, then returns the new rating and version. A second writer for the same match, such as a worker that just lost its partition, fails the condition. That condition is the only fence we need.
- **Redis follows the database.** The worker sends Redis only the version DynamoDB returned. If it crashes before that, Kafka redelivers, the write fails as a duplicate, and the worker re-sends the current rating. Redis ignores anything not newer, so re-sending is always safe.
- **Offsets are committed after both writes.** A crash replays at most the last batch, which the two rules above make harmless.

**Exact global rank without a 500M-entry index**

| Option | Cost of one rank | Problem at 500M players |
|---|---|---|
| `COUNT(*)` on a database index | Walks every higher entry: 250M for a median player | Seconds per query |
| One Redis sorted set | O(log N) | 60 GB on one single-threaded node, taking every write and every rank read |
| Sorted sets split by player | One count per shard, added up | Every rank read hits every shard |
| Sorted sets split by rating range | One shard, plus cached counts for the higher ranges | Ranges drift during the season, and the middle range runs hot |
| **A count of players at each rating (chosen)** | One array lookup | Needs whole-number ratings in a fixed range; equal ratings share a rank |

- **Why counting works here:** ratings are whole numbers from 0 to 10,000, so the counts are just 10,001 numbers. My rank is 1 plus the sum of the counts above my rating. The ranker turns the counts into "players above each rating" once a second, so a lookup is one array read.
- **The top list still needs names,** but only there. Each group keeps a sorted set of its players at or above a floor rating, set so about 5,000 players qualify, and the ranker merges them into the top 1,000. The floor only rises, so a set never misses anyone above it.
- **If scores weren't whole numbers in a fixed range,** such as total damage, I'd round them into bands and lose exactness inside a band. Sorted sets split by score range would be the fallback.

**Friends boards without fan-out on write**

| Option | Work | Problem |
|---|---|---|
| Fan-out on write: keep every player's friends board sorted, and push each rating change to every friend's board | About 100 writes per update, and 8,000 for the biggest lists: 5M writes/s at peak | Writes grow with friend count, so a burst becomes millions of writes |
| **Fan-out on read (chosen):** fetch the friend list, read each friend's rating, sort | About 100 lookups per view, at most 8,000 | Cost is per view, bounded by the cap, and cached for 3 s |

- **The read, step by step:**
  1. Get my friend list, cached for 60 s.
  2. Read every friend's rating from Redis in one pipelined batch per shard: 8 round trips in parallel, even for 8,000 friends.
  3. Sort and rank them. Each friend's global rank comes free from the snapshot.
  4. Cache the board for 3 s, and splice my own fresh rating in on every read.
- **The 8,000-friend case is fine:** 8,000 lookups take about 40 ms pipelined, and sorting 8,000 numbers takes under a millisecond.

**Partitioning:** Kafka and DynamoDB are partitioned by player ID, and Redis by group: 256 groups over 8 shards. A group is one Redis slot, so adding shards moves whole groups and never splits one.

**Hourly, daily and weekly boards (if asked):** these would rank the rating gained in a tumbling window, such as today since 00:00 UTC.
- Each window gets its own entries, counts and top sets, with the window in the key. A new window is a new key, and old ones expire.
- Gains can be negative, so a window's counts cover a range such as −2,000 to +2,000.
- A sliding "last 24 hours" board would need hourly buckets, plus a subtraction as each bucket ages out. I'd push back unless the product needs it.

### 5.3 Edge Cases
- **A late result**, up to 24 hours old, still counts once, because changes don't depend on order. Older results get 410.
- **The same match ID with different contents:** the first one counted wins. The mismatch is logged, and the server's build is flagged.
- **A player's first match of the season:** the script adds them to the counts for the first time, and the total ranked grows by one.
- **My rating changed after the snapshot:** the snapshot still counts me at my previous rating. If that was higher, subtract one. The entry keeps the previous rating and the time it changed.
- **A friend who hasn't played this season** appears at the bottom, marked unranked.
- **Deleting a player:** a tombstone version removes the entry and its count in the same script.

### 5.4 Cache
- **Invalidation:** none is needed. The snapshot is replaced every second, the CDN copy expires after 1 s, and friends boards after 3 s.
- **Stampede:** none on the hot key. The top list lives in every server's memory, and readers never fill a cache.
- **A cold start or a lost Redis copy:** rebuild it from DynamoDB (6.3). Meanwhile, rank and the top list serve the last snapshot, and friends boards read ratings from another region's copy.
- **Friend lists** are cached for 60 s, and served up to an hour old if the social service is down.

### 5.5 CAP Theorem

| Operation | During a partition |
|---|---|
| Submitting a result | **Available** while the game server can reach the primary region. Otherwise its journal holds the result and keeps retrying |
| Updating a rating | **Consistent.** One conditional write in one primary table. If the workers can't reach it, results wait in Kafka |
| Reading rank, the top list or a friends board | **Available, with bounded staleness.** Each region serves its own copy and reports `as_of`, even when cut off from the primary |
| Closing a season | **Consistent.** Waits until every result before the cutoff is counted (6.2) |

### 5.6 Trade-offs

| Choice | Instead of | What we gave up |
|---|---|---|
| Counts per rating for rank | Sorted sets over 500M players | Equal ratings share a rank, and ratings must be whole numbers in a fixed range |
| Rank from a 1 s snapshot | An exact rank after every write | Up to about 1 s of staleness in other players' moves |
| Friends on read | Fan-out on write | Each view reads up to 8,000 ratings; a 3 s cache bounds it |
| One write region, with read copies in 4 | Writers in every region | A region loss pauses rank updates until failover |
| Changes computed from the rating at match start | Changes from the current rating | Depends on the matchmaker stamping ratings; in return, order stops mattering |
| Redis for ratings | Reading DynamoDB | 45 GB of memory per region to keep in sync; saves about $200K a month |
| No live push | WebSockets | Boards update when opened or pulled down, not on their own |

---

## 6. Staff+ Deep Dives

These are hints for going past a working design. Pick the two or three topics the interviewer leans toward and expand from the cues.

### 6.1 Abuse, fraud and fair play
**Protects:** security and fair play.
- **The hard abuse looks valid:** win trading, boosting (a strong player on a weak account), smurfs, and bots farming weak lobbies. Each result passes every check, so look for patterns across matches.
- **Cheapest checks first:** caps and matchmaker checks inline on every result, then streaming detection of repeated pairings and short matches, then a daily graph scan for rings, then human review only for flagged players entering the top 1,000.
- **Act through the pipeline:** hide flagged players from the public top 1,000 and hold their rewards. A confirmed case becomes a correction result with its own match ID, so it applies once and can be reversed the same way.
- **Side doors:** friends boards are the expensive read, so rate-limit them per player and IP. A leaked server certificate is revoked, and its results are replayed from the archive as corrections.

### 6.2 Features with distributed consequences
**Protects:** consistency.
- **Season rollover without a 500M-row burst:** a player's first match of the new season computes their soft-reset start from last season's final row, then applies the change.
- **Closing a season:** stop accepting its results 1 hour after the end. Once Kafka has no backlog for it, freeze the snapshot as the final standings. Rewards go out once per (season, player) through an outbox.
- **Placement matches (if asked):** a player stays unranked until their 5th match, and the script adds them to the counts only then. One rule, in one place.
- **Changing the rating formula mid-season:** replay the archive with the new formula into `v2` rows, entries and counts. Diff `v1` against `v2` for the top 10,000 and a sample, switch reads with one flag, and keep `v1` for a week to roll back.

### 6.3 Rebuilding state vs. safely taking over ownership
**Protects:** durability and availability, and consistency.
- **Rebuilding is easy:** Redis is derived from DynamoDB. A parallel scan of 500M rows at 1M rows/s rebuilds a region in about 8 minutes, while servers keep using the last snapshot.
- **Ownership needs no leases:** a worker that lost its partition may keep writing for a moment. The conditional write fails for whoever applies a match second, and Redis ignores versions that aren't newer. The database's condition is the fence.
- **The ranker needs no lease either:** two rankers publish valid snapshots, and readers keep the newest by build time.
- **Regional failover:** the DynamoDB global table already has a replica in the standby region. Promote the standby Redis copy, point the results API there, and have game servers replay their 24-hour journals. Results that had replicated are dropped as duplicates; ones that hadn't get counted again, correctly.
- **Chaos tests:** kill a worker between its two writes, fail a Redis shard mid-burst, run two rankers, and lose the primary region and replay the journals. Expect no double counts, no losses, and counts that match a recount.

### 6.4 Corner cases
**Protects:** consistency.
- **The floor at 0:** store the raw sum, which can dip below 0, and rank max(0, raw). That keeps changes order-independent; a hard floor would make order matter near 0.
- **A top floor that's too high:** if the counts show fewer than 2,000 players at or above the floor, a backfill job scans DynamoDB for a lower floor before lowering it. Otherwise the floor only rises.
- **A game server's clock is off:** clamp `ended_at` to the last 24 hours and at most 5 s ahead. It only decides the season and the 24-hour window.
- **The same rating, reached in the same second:** the top list falls back to player ID, which is the same in every region.
- **The season boundary:** a match's end time decides its season, so a match that ends at 23:59:58 counts in the old one.
- **Ratings outside 0 to 10,000:** clamp them for ranking, and alert, because a formula bug usually shows up there first.

### 6.5 Production readiness
**Protects:** availability and freshness.
- **SLOs with error budgets** for freshness and read p99 in every region. Alert on how fast the budget burns, not on blips.
- **A synthetic player in every region** plays a fake match every 10 s and measures when its rank changes. Test accounts never appear publicly.
- **The exactness check:** nightly, recount ratings from a DynamoDB export and compare with the live counts. Hourly, compare 100K sampled players between DynamoDB and every region's Redis.
- **Kill switches:** freeze the ladder on the last snapshot, serve friends boards from cache only, or answer "my rank" as a top-percent band under overload.
- **Burst readiness:** an events calendar pre-scales workers and DynamoDB before tournaments and daily resets, and a load test runs at twice the last peak.
- **Safe change:** run a new formula in shadow on the same Kafka input and diff the outputs. Roll workers out with cooperative rebalancing, so partitions move a few at a time.

### 6.6 Cost (COGS)
**Protects:** cost.
- **Price it:** about $40K a month at US list prices, or $0.08 per 1,000 daily players, under the $0.10 target.
- **DynamoDB is half of it:** 500M conditional writes a day ($9.4K) plus the global-table replica ($9.4K). Dropping the replica saves $9.4K but turns a region loss into hours of frozen rankings, so I'd keep it.
- **Redis is next:** 64 nodes across 4 regions ($8.2K). Reserving them for a year cuts about 30%.
- **Egress to players** is about 100 TB a month ($8.1K). ETags make an unchanged refresh a 304; add a default page of 20 rows and Brotli compression. Assume 40% less.
- **Turned down:** reading friends' ratings from DynamoDB, which would cost about $200K a month in reads, and fan-out on write, at 5M writes/s at peak.
- **Result:** about $35K a month, or $0.07 per 1,000 daily players.

---

## 7. Bottlenecks & Fault Tolerance

**At 10 times the traffic** (500K updates/s and 1.2M reads/s at peak), the bottlenecks arrive in this order:
1. **Friends-board reads** come first: about 19M Redis lookups a second per region. Add read replicas, cache boards for 5 s, and cap the work for the largest friend lists.
2. **DynamoDB writes** come next. 500K conditional writes/s works, but costs about $190K a month. Move each player's state into the workers as keyed state with a changelog, such as Kafka Streams, and write DynamoDB as periodic snapshots instead.
3. **Redis scripts** reach 60K/s per shard: double the shards, and move groups whole.
4. **The ranker doesn't move:** it still reads 10 MB a second. That's the payoff of counting.

| Failure | Impact | Response |
|---|---|---|
| A results API instance dies | In-flight posts fail | The load balancer reroutes, and game servers retry with the same match ID |
| A Kafka broker or AZ dies | None | 3 replicas across AZs; an acknowledged write is on at least 2 |
| A worker dies | Its partitions lag a few seconds | The group rebalances, and redelivered records are duplicates that change nothing |
| DynamoDB throttles | Rankings lag | Results wait in Kafka, and workers back off; reads are unaffected |
| A Redis shard dies | Briefly no ratings for one-eighth of the players in that region | Promote its replica, then rewind the workers a minute; re-sent versions fill any gap |
| The ranker stalls | Rank and the top list age | The second ranker keeps publishing, and servers keep the last snapshot |
| The social service is down | Friend lists can't refresh | Serve cached lists up to an hour old |
| The primary region goes down | Rank updates pause; reads continue elsewhere | Fail over writes (6.3); game servers replay their journals |

**Security:** mTLS and signed results from game servers; tokens and rate limits for players; deleted players removed everywhere.
**Monitoring:** end-to-end freshness per region, Kafka lag, DynamoDB throttling, Redis lookups per node, snapshot age, and rejected results.
**Rollout:** a canary region for the read path; workers and rankers roll with cooperative rebalancing; automatic rollback on freshness or p99.

**Recap:** Kafka turns bursts into lag instead of loss. One conditional write per player result makes each match count exactly once, in any order. Counting players at each rating turns "exact rank over 500M players" into one array lookup. **The main bottleneck** is the friends-board read fan-out. **The main trade-off** is that rankings lag by a few seconds, in exchange for a design this small.

---

## Appendix: Interview Delivery

- **Opening:** "Results arrive at up to 50K a second after tournaments, and 500M players want their rank and their friends' standings within seconds. The hard parts are not losing results in a burst, counting each one once, ranking exactly without scanning 500M rows, and friend lists from 15 to 8,000. What's a rating, can ratings tie, and how fresh is fresh enough?"
- **Push back:** "A perfectly consistent global ranking after every write would push all 50K writes a second through one ordered structure. Rankings a second or two behind are what make this cheap, and players won't notice." And: "If ratings are whole numbers in a fixed range, I don't need a sorted index for rank at all."
- **Likely follow-ups:**
  - *A game server retries after a timeout?* The match ID is already in the player's row, so the conditional write fails and nothing changes.
  - *A result arrives late?* It still counts once. Changes come from the rating at match start, so order doesn't matter.
  - *How do you rank exactly without a sorted index?* Count players at each rating; my rank is 1 plus the count above me.
  - *What about a player with 8,000 friends?* Read 8,000 ratings in one pipelined batch, about 40 ms, and cache the board for 3 s.
  - *Why not fan out to friends on write?* With 100 friends on average, a 50K/s burst becomes 5M writes a second.
  - *What if ratings were decimals?* Round them into bands and accept an inexact rank inside a band, or fall back to sorted sets split by score range.
- **References:** DynamoDB documents conditional writes and optimistic locking with a version number. Redis documents sorted sets for leaderboards, and Lua scripts that run atomically when all their keys share one hash slot. Kafka documents idempotent producers, and `acks=all` with `min.insync.replicas`.
- **Questions for the team:** How do players react when their rank lags today? How often does the rating formula change mid-season?
- **Level:** this answer targets Staff. It goes beyond Senior in the exactly-once write that needs no leases (5.2, 6.3), in the exact rank by counting (5.2), and in pricing the system (6.6).
