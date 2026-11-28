# Designing an Online Chess Platform with Leaderboards (Concise)

> Think Lichess or Chess.com. Players are matched by rating, play timed games in real time, and climb a leaderboard for each time control. The central idea is that **each live game is owned by one server, which holds its board and its clock**. Because only one server ever changes a game, moves need no coordination between servers. Three things are hard: keeping the clock fair when networks lag, never losing a game in progress, and ranking millions of players. All numbers below are assumptions.

---

## 1. Requirements

**Functional (top 3)**
1. A player can **ask for a timed game**, such as 3+2 blitz, and be **matched with an opponent of similar rating**.
2. Two players can **play in real time**. The server accepts only legal moves and runs both clocks, and when the game ends, **both players' ratings change**.
3. Anyone can **see the leaderboards**: the top players for each time control, worldwide and per country, plus **their own rank**.

**Non-functional**

| Requirement | Target |
|---|---|
| Latency | A move's round trip takes under 100 ms at p99 within a region, and players in popular time controls are matched within 10 s at p95 |
| Correctness | The board and clocks are never wrong, no illegal move is ever applied, and nobody loses on time because of normal network lag |
| Durability | A live game survives a server crash, and a finished rated game and its rating change are never lost |
| Availability | Games are playable 99.95% of the time; leaderboards may lag a few seconds but can always be read |
| Scale | 10M daily users, 1M players in games at peak, and about 10M active players on each time control's leaderboard |
| Security and fair play | Only the two seated players can act in a game, engine users are caught within about 20 rated games, and no account is banned without human review |

**Out of scope:** bots, puzzles, tournaments, chat and correspondence chess. Catching engine users goes beyond enforcing legal moves, so it's covered as a deep dive (6.1).

---

## 2. Estimation (only numbers that decide something)

| Quantity | Math | Result | Decision |
|---|---|---|---|
| Live games | 1M players in games ÷ 2 | 500K games at peak | At about 5 KB each, that's 2.5 GB, which would fit in one server's memory. But that server would be a single point of failure holding 1M connections, so **games are spread across about 25 servers** |
| Moves | 500K games × one move every 4.5 s | About 110K moves/s at peak | Checking a move takes microseconds, but writing each one to a database would need a large cluster. So **moves are appended to a log (Kafka)** instead |
| Connections | 1M players | 1M WebSockets | At about 100K per gateway, that's **10 or more gateways**, kept separate from the game servers |
| Games finished | 10M users × 5 games | 50M a day, about 2K/s at peak | Each finished game means one rating update for both players and one archived game |
| Rating updates | 50M games × 2 players | About 3.5K/s at peak | Easy for one Postgres primary, at two rows per transaction |
| Leaderboard size | About 10M active players per time control | About 1 GB per sorted set | **Fits on one Redis node.** Updating a score and looking up a rank each cost O(log N) |
| Archive | 50M games × 2 KB of compressed PGN | 100 GB a day | Finished games never change, so they go to object storage behind a CDN |

---

## 3. Entities and APIs

**Entities:** Player; Rating, kept per time-control category, with a rating, a deviation (how uncertain it is) and a volatility; Game; Move, ordered by `ply`, the half-move number; MatchTicket, a player's request to be matched; and Leaderboard entry.

**REST**, for requests that get a single response:

```http
POST   /v1/matchmaking/tickets   {"time_control": "3+2"}        → 201 {ticket_id}; the match arrives over WebSocket
DELETE /v1/matchmaking/tickets/{ticket_id}                      → 204, stop searching
GET    /v1/games/{game_id}                                      → board (FEN), clocks, moves, status: reconnect or replay
POST   /v1/games/{game_id}/resign
GET    /v1/leaderboards/blitz?scope=global&limit=100            → top 100 (cached about 30 s)
GET    /v1/leaderboards/blitz?scope=country:IN&limit=100
GET    /v1/leaderboards/blitz/me                                → {rank, rating, percentile}
```

**WebSocket**, for the live game:

```jsonc
// server → player
{ "type": "match_found", "game_id": "g42", "color": "white", "clocks": {"white": 180000, "black": 180000} }
// player → server
{ "type": "move", "game_id": "g42", "ply": 7, "uci": "e7e8q" }
// server → both players
{ "type": "move_applied", "ply": 7, "san": "e8=Q+", "fen": "...", "clocks": {"white": 171200, "black": 174300} }
{ "type": "move_rejected", "ply": 7, "reason": "illegal_move" }
{ "type": "game_over", "result": "0-1", "reason": "timeout", "rating_change": {"white": -8, "black": 8} }
```

- Each move is identified by its game and its `ply`. A duplicate is ignored, and a move for the wrong `ply` or out of turn is rejected.
- `move_applied` means the move was checked **and written to the durable move log**, so a move players have seen is never lost.
- The server takes the player's identity from the auth token, never from the message.

---

## 4. High-Level Design

**v1, the simplest version:** one server keeps every game in memory. Clients poll for moves, and each move is written to Postgres. The leaderboard is `ORDER BY rating LIMIT 100`, and a player's rank is `COUNT(*) WHERE rating > mine`.

**Where v1 breaks:**
- One server holds 1M connections, so its crash loses every live game.
- Polling delays every move, which makes the clocks unfair.
- 110K database writes a second is far more than one Postgres can take.
- The rank query is slow for players far down the list, because it counts every player above them.

**v2, built one requirement at a time:**
1. **Matchmaking.** A match request goes into a Redis sorted set, `pool:{time_control}`, scored by rating. Every second, a pairing pass matches each waiting player with the closest rating inside a window, and the window **widens the longer they wait**. The matchmaker then creates the game on the server that will own it and sends both players `match_found`.
2. **Play.** Each player's WebSocket connects to a gateway. The gateway looks up the game's owner in Redis and forwards the move. The owner checks the move with the rules engine, updates the clock, appends the move to Kafka (keyed by `game_id`), and sends `move_applied` to both players. When the game ends, the owner appends the **result** to the same log. The **Result service** reads it from there, updates both ratings in one Postgres transaction, and saves the game to object storage as PGN. If Postgres is down, the result simply waits in Kafka until it's back.
3. **Leaderboard.** Each rating change also writes an outbox row in the same transaction, and a relay publishes it to a **rating-events topic** in Kafka. The **Leaderboard updater** reads those events and updates the sorted sets for eligible players, `lb:{category}:global` and `lb:{category}:{country}`, with `ZADD`. The API serves the top 100 from a cache and answers "what's my rank?" with `ZREVRANK`.

**Kafka carries two different streams.** Game servers write the **move log**: moves, clocks and results. Postgres, through the outbox relay, writes **rating events**. Postgres never writes moves.

**Live play and matchmaking**

```mermaid
flowchart LR
    CL["Players"] -->|WebSocket| GW["Gateways"]
    CL -->|REST| API["API"]
    API --> MM["Matchmaker"]
    MM --> POOL[("Redis: pools")]
    MM -->|create game| GS["Game servers: board and clock in memory"]
    GW --> ROUTE[("Redis: routing")]
    GW -->|moves| GS
    GS -->|moves, clocks, results| LOG[["Kafka: move log"]]
```

**Results and leaderboards (asynchronous)**

```mermaid
flowchart LR
    LOG[["Kafka: move log"]] -->|results| RES["Result service"]
    RES --> RDB[("Postgres: ratings, outbox")]
    RES --> ARC[("Object storage: PGN")]
    RDB -->|outbox relay| EVT[["Kafka: rating events"]]
    EVT --> LBU["Leaderboard updater"]
    LBU --> LB[("Redis: sorted sets")]
    API["API"] -->|top 100, my rank| LB
    API --> CDN["CDN: top 100, archived games"]
```

**Data**

| Store | What it holds | Why |
|---|---|---|
| Game server memory | Each live game's board (FEN), clocks and position history | Checking a move takes microseconds, and with one writer per game there are no locks |
| Kafka move log, partitioned by `game_id` | Every accepted move with the clocks after it, and each game's result | Durable and in order for each game. It's replayed to rebuild a crashed game, and results wait here if Postgres is down |
| Kafka rating events, partitioned by `player_id` | One event per rating change, published from the Postgres outbox | Feeds the leaderboard without writing to two places at once |
| Redis | Matchmaking pools, and which server owns each game, with where the game's moves start in the log | Fast and short-lived, and easy to rebuild |
| Postgres | Players, their rating in each category, and rating history, unique per game and player | The source of truth for ratings, where both players are updated together |
| Redis sorted sets | `lb:{category}:{scope}`: each player, scored by rating | Updates and rank lookups cost O(log N), and the sets can be rebuilt from Postgres |
| Object storage + CDN | Finished games as PGN | They never change, so they're cheap to store and easy to cache |

**Cache:** the top-100 lists are cached for about 30 s, since they barely change. "My rank" isn't cached, because one `ZREVRANK` takes microseconds. Archived games stay on the CDN indefinitely. Live games are never cached, because the owner's memory is the truth.

---

<div style="page-break-before: always"></div>

## 5. Deep Dives

**How each non-functional requirement is met**

| Requirement (target) | How it's achieved | Where | Proved by |
|---|---|---|---|
| Latency (move under 100 ms p99; match within 10 s p95) | Moves are checked in the owner's memory in microseconds and travel over WebSockets, with no polling. The only wait is a batched Kafka write of a few ms. The match window widens with waiting time | 4, 5.2 | Load test at 110K moves/s (5.1); p95 wait per segment (6.4) |
| Correctness (board and clocks never wrong; no lag losses) | One owner per game decides in a single thread. The rules engine checks every move, the server keeps the clock with a capped lag credit, and each move is keyed by `ply`. A fenced takeover guarantees a single owner | 5.2, 6.3 | Duplicate and wrong-ply tests, buzzer tests 1 ms either side (5.1), takeover chaos tests (6.3) |
| Durability (crashes lose no game, result or rating) | `move_applied` is sent only after Kafka (3 replicas, `acks=all`) confirms. Results go through Kafka, and ratings change in one transaction with a unique history row | 5.2, 6.3 | Kill a game server mid-game; run the rating update twice (5.1) |
| Availability (games 99.95%; leaderboards always readable) | Gateways hold no state, a crashed owner is replaced after a pause of about 3 s, and leaderboards are served from cache and replicas | 5.2, 5.4, 6.4, 7 | Failure drills from the table in section 7; leaderboard rebuild test (5.1) |
| Scale (1M players in games; 10M per leaderboard) | Games are sharded across about 25 servers, gateways and Kafka partitions scale out, and each leaderboard is one Redis sorted set at O(log N) | 2, 7 | Load test at peak rates (5.1); the 10× plan (7) |
| Security and fair play (seated players only; engine users caught) | Every action is authenticated and rate limited. Cheat detection scores each player over many games, and a person reviews every ban | 6.1, 7 | How many past confirmed cheaters it catches, and how often appeals overturn a ban |

### 5.1 Tests that matter
- **The same move sent twice,** with the same `ply`, is applied once. **A move for the wrong `ply`** is rejected.
- **A move that arrives 1 ms before the clock runs out, and one that arrives 1 ms after,** get the same, predictable result on every run.
- **Killing a game server mid-game** resumes the game on a new owner with the identical board and clocks.
- **Running the rating update twice** for one game changes the ratings only once.
- **After a full rebuild, the leaderboard matches Postgres,** both the top 100 and a sample of ranks.
- **Under load:** 110K moves a second with p99 under 100 ms, 3.5K rating updates a second, and leaderboard reads at 10 times normal with Redis CPU under 50%.

### 5.2 Core flows

**The clock (the hardest part)**

- **The server keeps time, not the client.** When a move arrives, the server works out how long the player took: the arrival time, minus when the turn started, minus a **lag credit**. The lag credit is the player's one-way network delay, measured with pings, and it's **capped** at a few hundred milliseconds so it can't be abused. The timeout fires at the turn's start plus the time left plus the lag credit, so a move that was really made in time never loses on time.
- **Kafka only records; it never decides.** The owner works out the clocks and timeouts in memory, and Kafka stores the outcome so the game can be rebuilt after a crash. `move_applied` goes out only after Kafka confirms the write, which takes a few milliseconds, so a move players have seen is never lost.
- **One owner decides "move or timeout" in a single thread,** so a move at the buzzer has exactly one outcome.
- **Clients count down on their own screens,** but **reset to the server's clocks** on every update, so the two never drift apart.

**Never losing a live game**
- **A disconnect needs no rebuild.** The game keeps running on its owner, clock included. The player reconnects to any gateway and gets the board and clocks from the owner. If a gateway crashes, every player on it does the same.
- **Only an owner crash uses the log.** Each owner holds a **lease with an epoch number** for its shard of games, stored in etcd (6.3). If the owner dies, a new server takes the lease with epoch + 1 and **replays the game's moves from Kafka** to rebuild the board and clocks.
- **Replay reads only what it needs.** A partition holds many games, so the routing record stores where each game's moves start. Recovery reads each affected partition once, from the oldest live game's start, and rebuilds all of its games in one pass, in a few seconds.
- **The new owner fences the old one before replaying,** so the old owner can't write or confirm anything afterward (6.3).
- **Recovery time isn't charged to the player whose turn it was.** Their clock resumes from its last logged value.

**Matchmaking window.** A player can be matched with anyone within `50 + 10 × seconds waited` rating points. The window starts wider for new players, whose rating is still uncertain, and same-region opponents are tried first.

**Rating update, exactly once.** Ratings use Glicko-2 per category; the simple way to explain it is Elo, `R' = R + K·(S − E)`. Both players' ratings change in **one Postgres transaction**, together with a `rating_history` row that is **unique per game and player**. If the update is retried, it hits that unique key and does nothing. The same transaction writes the **outbox** event for the leaderboard.

**Leaderboard**
- **Who appears:** players with at least 10 rated games in the category, a settled rating (low deviation), and a game in the last 30 days. A nightly job removes inactive players with `ZREM`.
- **Writes:** one `ZADD` per rating change, about 3.5K a second at peak. Redis handles over 100K operations a second, so this is light.
- **Reads:** the top 100 is `ZREVRANGE 0 99`, cached for about 30 s. A player's rank is `ZREVRANK` + 1, and their percentile is rank ÷ `ZCARD`.
- **Ties:** Redis orders equal scores by member ID. If a tie should go to whoever reached the rating first, add a small fraction to the score based on when they reached it.
- **Recovery:** if Redis is lost, rebuild it from Postgres with one scan of about 10M rows per category, which takes a few minutes. Meanwhile, keep serving the last cached top 100.

### 5.3 Edge cases
- **A player disconnects.** Their clock keeps running, so dropping the connection never buys time. The opponent sees a "disconnected" notice, and reconnecting brings back the board and clocks. If nobody makes a first move within 30 s, the game is aborted and isn't rated.
- **Both players act at the buzzer,** such as a resignation and a timeout at the same moment. The owner's single thread handles events in the order they arrive, so the first one wins.
- **A player runs out of time, but the opponent can't checkmate,** for example because they have only a king left. The game is a draw, not a win.
- **A player changes country.** They're removed from the old country's leaderboard and added to the new one.
- **New players** with only a few games never appear on leaderboards, which stops fresh accounts from farming a top spot.
- **Rating events arrive out of order.** Each event carries a version number per player, and the updater ignores anything older than what it already has.

### 5.4 CAP, per operation

Each operation makes its own choice when the network splits:

| Operation | During a network partition |
|---|---|
| Playing a game | **Consistent.** Only the lease holder may accept moves. If the owner is cut off, the game pauses briefly rather than risk two owners |
| Matchmaking | **Available.** Pools can be rebuilt, and at worst players join the queue again |
| Rating update | **Consistent.** It needs the Postgres primary. Until that's reachable, the result waits in Kafka and is applied later, exactly once |
| Leaderboard reads | **Available.** Results can be a few seconds stale, served from replicas and the cache |

### 5.5 Trade-offs

| Choice | Instead of | What we gave up |
|---|---|---|
| One in-memory owner per game | Replicating every move to several servers | A short pause while a crashed game is replayed |
| A Kafka move log | A database write for every move | A crashed game has to be rebuilt by replay |
| A server-owned clock with a capped lag credit | Clocks timed by the client | Players on very slow connections still lose a little time |
| A Redis sorted set per leaderboard | SQL `ORDER BY` and `COUNT` | A second copy of ratings that runs a few seconds behind |
| An exact rank for everyone | An approximate percentile | Fine at 10M players, but it needs sharding at about 1B (section 7) |

---

## 6. Staff+ Deep Dives

### 6.1 Fair play and anti-cheat
- **Protects:** security and fair play. It catches engine users while keeping false bans rare.
- **The problem:** an engine user's moves are all legal, so the rules engine can't stop them. One engine-like game proves nothing, so evidence has to build up per player over many games.
- **Signals:** how often a player picks the engine's top move, weighted by how hard the position was; loss per move against their rating band; the same think time on easy and hard moves (premoves excluded); rating jumps; and reports.
- **Cost:** a quick 10 ms pass on every rated game, plus a 1 s deep pass only on the most suspicious 1% and on new top-100 players. That's about 930 cores, roughly 2% of deep-checking everything.
- **Action:** human review first, then a ban, leaderboard removal, and rating refunds to opponents that are safe to retry. Nothing happens mid-game. The trade-off is that a careful cheater takes longer to catch.

### 6.2 Queued moves (premoves)
- **Protects:** latency and correctness. A queued move plays at once, whatever the player's connection, so slow links don't lose on time.
- **The problem:** a premove kept on the client waits a full round trip (200 ms or more on mobile) before it's sent, and in bullet that decides games.
- **The design:** the server holds one premove per player. Right after applying the opponent's move, in the same thread, it plays the premove if it's still legal, or drops it with `premove_dropped`.
- **Clock and logging:** a premove costs a fixed 0.1 s, with no lag credit. It's logged with `premove: true`, so anti-cheat ignores its zero think time. After a crash, the client sends it again.

### 6.3 Rebuilding a board vs. safely taking over a game
- **Protects:** durability, correctness and availability. A crash loses no confirmed move, never leaves two owners, and costs only a pause of about 3 s.
- **Rebuilding is easy.** About 80 moves replay in microseconds, and the 3 s lease timeout dominates the takeover time. So no snapshots until a measurement shows replay is the slow step.
- **Taking over safely, in order:**
  1. Take the shard's lease in etcd with a compare-and-swap to epoch e + 1.
  2. Fence the old owner through the shard's Kafka transactional producer, so it can't write or confirm moves.
  3. Read to the end, then serve.
  4. The old owner also stops itself just before its lease expires.

  Tagging moves with the epoch alone isn't enough, because the old owner could still confirm a move that the new one ignores.
- **Fair clocks:** the log stores time remaining, so server clocks needn't agree. The player to move resumes from their last logged time; the doubt goes to them. Play restarts with a 3 s countdown, and a game recovered more than twice is aborted as unrated.
- **Chaos tests:** the old owner dies before Kafka confirms a move (the client resends it, and it's applied once); it loses etcd but not Kafka (it's fenced); the new owner dies mid-recovery (the next epoch takes over).

### 6.4 Production realities
- **Protects:** availability and latency. Deploys and recoveries don't end games, and match times stay within target.
- **Deploys:** a draining server hands its shards off with a `handoff` record holding exact clocks, so games pause for only tens of milliseconds. Rollouts go in 5–10% waves after a canary, with automatic rollback. CI replays archived games so old and new versions rebuild games identically.
- **The client during recovery:** it reconnects with backoff and jitter. On `game_recovering`, it shows "Game paused" with frozen clocks. After `resume`, it resends any unconfirmed move and premove, which is safe because both are keyed by `ply`. It never declares a timeout itself.
- **Tuning the matchmaking window:** log wait times, matched gaps, cancellations and early aborts per segment of players. Set goals such as a blitz p95 wait under 10 s, with guardrails. Test changes in an offline simulator, then in a 5% A/B test.

---

## 7. Bottlenecks and Failures

**At 10 times the traffic** (10M players in games), the bottlenecks arrive in this order:
1. **Gateways and game servers** scale out first: gateways hold no state, and game servers are sharded by game. Kafka adds partitions as moves near 1.1M a second.
2. **Rating writes** come next, at about 35K a second. Shard players by `player_id`, and split the two-player transaction into two updates that are safe to retry.
3. **Leaderboards** come last. They're fine up to about 100M players per set with read replicas. At about 1B, split each one by rating range and keep a count per range.

| Failure | Impact | Response |
|---|---|---|
| A gateway dies | Its connections drop | Clients reconnect to any gateway |
| A game server dies | Its games pause for about 3 s | A new owner takes over (6.3) |
| A Kafka broker dies | None | 3 replicas and `acks=all`; a new leader takes over |
| Redis pools or routing are lost | Waiting players leave the queue | Clients rejoin; owners re-register their games |
| Redis leaderboards are lost | Leaderboards go stale | Serve the cached top 100; rebuild from Postgres in minutes |
| The Postgres primary is down | Ratings update late | Fail over; results wait in Kafka and are applied once |
| A region goes down | Its games pause | Players move to another region; games replay from the replicated log |

**Security:** every action is authenticated, so only the two seated players can move or resign. Moves and queue joins are rate limited, and cheat detection runs on the move log (6.1).
**Monitoring:** move latency, lag credit, the rate of games lost on time, Kafka lag and leaderboard freshness.
**Rollout:** a canary, then waves with automatic rollback (6.4).

**Recap:** one in-memory owner per game, backed by a durable move log, keeps games correct and recoverable. **The main bottleneck** is connections and game servers, and both scale out. **The main trade-off** is a brief pause on failover, in exchange for no coordination on every move.

---

## Appendix: Interview Delivery

- **Opening:** "Chess is turn-based, so each game is a small state machine with a single writer. The hard parts are a fair clock under network lag, surviving crashes, and ranking millions of players. Before I start: is it human against human only? Which time controls? Do leaderboards need exact ranks?"
- **Push back:** "Giving every player an exact rank is cheap at 10M players with a sorted set. At a billion, I'd suggest an approximate percentile for players far down the list."
- **Likely follow-ups:**
  - *Who ran out of time first, when there's lag?* The owner decides in a single thread, using the arrival time minus a capped lag credit.
  - *What if a game server crashes?* A new owner takes the next epoch, replays the move log, and resumes with the clocks as logged.
  - *What if a player disconnects?* There's nothing to rebuild. The game lives on its owner, and reconnecting fetches the board and clocks.
  - *Elo or Glicko-2?* Elo is simple. Glicko-2 also tracks how certain a rating is and how long a player has been away, so new and returning players settle faster.
  - *Why not SQL for the leaderboard?* Counting rank with `COUNT(*)` walks every higher-rated row. A sorted set answers in O(log N).
  - *How are ties ranked?* Redis orders equal scores by member ID, and a small fractional score can rank whoever reached the rating first higher.
- **References:** Lichess (open source, `lichess-org/lila`) uses Glicko-2 and lag compensation on the server; Redis documents sorted sets as the standard leaderboard structure.
- **Questions for the team:** How do you catch cheating at scale today? How fresh do leaderboards need to be for your players?
