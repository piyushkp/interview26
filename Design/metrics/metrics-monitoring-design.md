# Designing a Metrics Monitoring System (Datadog / Prometheus-style)

> Services on 10K hosts in 3 regions emit metrics: counters, gauges and histograms with labels. Engineers graph them on dashboards and get paged when a rule holds for long enough. The load is 10M active series, sampled every 10 s: **1M samples a second, write-heavy and append-only**, with reads that are mostly recent aggregations and that spike tenfold during incidents. The central idea is to **treat a sample as an idempotent append keyed by (series, timestamp)**. Agents buffer and retry, Kafka makes every accepted sample replayable, and two identical ingester copies make any node disposable. Storage is a purpose-built time-series layout: an in-memory head, then **compressed 2-hour blocks in object storage** (about 1.5 B a sample instead of 16), rolled up as data ages. Alerting gets its own path, because **monitoring has to keep working during the outage it reports**. All numbers below are assumptions unless the problem gave them.

---

## 1. Clarify the Requirements

**Questions I'd ask, with the answers I'll assume:**

| Question | Assumption |
|---|---|
| Who sends metrics, and how? | Services on 10K hosts and their Kubernetes pods, in 3 regions. Each exposes a `/metrics` endpoint; an agent on every host scrapes it |
| What kinds of metrics? | Counters, gauges and histograms (fixed buckets). Percentiles come from histograms, never from averaging p99s |
| How many series? | About 1K per host: **10M active series**. Deploys replace pods, so about 2M new series appear a day |
| Resolution and retention? | 10 s raw for 15 days, 5-min rollups for 90 days, 1-hour rollups for 13 months |
| How late can data arrive? | Up to 1 hour late (an agent's buffer after an outage). Anything older, or more than 10 min in the future, is rejected |
| Who are the tenants? | About 500 teams in one company. Each team writes to its own tenant and may be granted read access to others |
| What happens when a source goes silent? | Its `up` metric becomes 0 and its series go stale after 5 min. "No data" must be alertable, not shown as zero |
| How fast must a page go out? | Within about a minute of a rule's condition holding for its `for` duration |

### Functional Requirements (top 3)
1. Services (through agents) should be able to **send metrics**: a name, labels, a timestamp and a value, at high volume.
2. Engineers should be able to **query and graph metrics** over any time range, with aggregation (sum, avg, rate, p99 by label).
3. Engineers should be able to **define alert rules** and **get notified** (PagerDuty, Slack) when a condition holds for a set duration.

Writes are asynchronous and batched. Queries are synchronous reads. Alert evaluation is a periodic background read that produces notifications.

### Non-Functional Requirements

| Requirement | Target |
|---|---|
| Ingest scale | 10M active series; 1M samples/s steady, 2M/s while agents catch up after an outage; 2M new series a day |
| Freshness and alert latency | A sample is queryable within 15 s at p99 of being scraped. A page goes out within 60 s at p99 after a rule's condition has held for its `for` duration |
| Query latency | Dashboard queries over the last hour answer within 1 s at p99; 30-day ranges within 5 s at p99 |
| Availability and durability | Alerting 99.99%; ingestion 99.95%, and an outage under 1 hour loses nothing because agents buffer; dashboards 99.9%. An acknowledged sample is never lost while its region survives. Retention: 15 days raw, 90 days at 5 min, 13 months at 1 h |
| Consistency | Each (series, timestamp) is stored once. Reads may lag ingestion by up to 15 s. A page may be duplicated, but never missed |
| Security and isolation | Only authenticated agents write, and only into their own tenant. Teams read only tenants they're granted. One team can't exhaust shared capacity |
| Cost | Under $5 a month per 1,000 active series, growing with active series and samples, not with queries |

Sections 5 and 6 show how each of these is met, using these exact names.

### Scope
- **In scope:** collection, ingestion, time-series storage, rollups and retention, the query path, alert rules, evaluation and notification, and per-tenant limits.
- **Out of scope:** logs, traces, ML anomaly detection, the dashboard UI itself (Grafana talks to our query API), and billing. SLO burn-rate alerts come up as a feature in 6.2.
- **What shapes the design most:** 1M appends a second that must never be lost, storage that is cheap enough to keep 13 months, high-cardinality blowups, and alerts that stay timely while the system is under stress.
- **Scoping decision:** "I'll design the write path and the storage layout first, because a lost sample can't be recovered and storage decides cost. Then queries, then alerting. I'll push back on one thing up front: I don't want a global, single-region backend. Monitoring that depends on cross-region links goes blind exactly when a region has trouble, so each region gets its own cell."

---

## 2. Estimation & Scale (Read vs. Write Heavy)

I'll only work out numbers that change a decision.

| Quantity | Math | Result | Decision |
|---|---|---|---|
| Samples | 10M series ÷ 10 s | **1M/s** steady; 2M/s when agents flush 1-hour buffers at 2× | Size for 2M/s, and put a durable log in front so a bigger burst waits instead of failing |
| Ingest bytes | 1M/s × ~30 B per sample on the wire (labels dominate, after compression) | 30 MB/s fleet; 10 MB/s per regional cell | Small for Kafka: 32 partitions per cell, 24 h retention = 2.6 TB per cell with 3 copies |
| Raw size | 1M/s × 16 B (8 B timestamp + 8 B value) | 1.4 TB a day; 21 TB for 15 days | Too much to keep as rows: **compress** |
| Compressed size | Gorilla encoding: delta-of-delta timestamps, XOR'd floats, ~1.5 B per sample | **130 GB a day; 1.9 TB for 15 days** | A purpose-built time-series layout, about 10× smaller |
| Rollups | 5-min: 4 values (min, max, sum, count) every 5 min = 13% of raw, 90 days. 1 h: 1.1% of raw, 13 months | 1.5 TB + 0.6 TB | Object storage holds everything: about 4 TB, about $90 a month. **Storage isn't the cost; compute is** |
| Head memory | 10M series × ~8 KB (labels, index, 2-3 h of chunks) | 80 GB per copy fleet-wide; 27 GB per cell | Fits one big host per cell today, but not at 10× (800 GB), so **shard by series** from the start |
| Rule evaluations | 20K paging rules every 15 s + 80K other rules every 60 s | 2.7K evaluations/s, about 1.5K samples each = 4M samples/s | Cheap, but must not queue behind dashboards: **its own query pool** |
| Dashboard queries | 2K open dashboards × 20 panels ÷ 30 s refresh | 1.3K queries/s; 6.7K/s in an incident (5×) | |
| Samples scanned | 1.3K/s × 2K series × 360 points (1 h) | 940M samples/s uncached = about 47 cores; 235 in an incident | **Cache results and recompute only the last 10 minutes:** 6× less for a 1-hour panel, far more for longer ones |

**Read vs. write:** by requests it's write-heavy, 1M samples/s in against about 4K queries/s. By bytes touched, uncached reads would dominate, which is why the results cache matters. **Skew:** writes spread evenly over series. The hot spots are incident read storms, where everyone opens the same dashboards at once, and a few big tenants (one team can own 30% of series). **Single-host check:** one large Prometheus could hold a cell's 27 GB head and 333K samples/s today. But it would be a single point of failure during incidents, couldn't keep 13 months, and has no path to 10×. So the design shards and replicates.

---

## 3. Core Entities & APIs

### 3.1 Core Entities (first draft)
- **Tenant**: a team, with its API identities, limits and read grants.
- **Series**: a metric name plus a sorted label set, identified by a hash of tenant, name and labels.
- **Sample**: (series, timestamp, value). The pair (series, timestamp) is its identity.
- **Block**: an immutable, compressed chunk of samples for a time range and resolution, with its label index.
- **Alert rule**: a query, a condition, a `for` duration, labels and a route. **Recording rules** precompute a query into a new series.
- **Alert instance**: one firing label set of a rule, with its state (pending, firing, resolved) and when it became active.
- **Silence**: matchers and a time window that suppress notifications.

### 3.2 APIs

Agents push over HTTPS with mTLS. Engineers and Grafana query over REST with an SSO token. The wire format for writes is the Prometheus remote-write protobuf, snappy-compressed; it's shown here as JSON for readability.

```http
POST /api/v1/push                         (agents only; mTLS identity → tenant)
Content-Type: application/x-protobuf    Content-Encoding: snappy
{"timeseries": [
  {"labels": {"__name__": "http_requests_total", "service": "checkout", "pod": "co-7f9", "code": "500"},
   "samples": [[1764547200000, 1042], [1764547210000, 1057]]}, ...]}      (up to 2,000 samples)
→ 204                    all samples durable in Kafka (2 of 3 replicas)
→ 400 {"accepted": 1990, "rejected": {"too_old": 6, "invalid_label": 4}}   valid ones stored; don't retry
→ 429 Retry-After: 5     tenant over its sample rate or series limit; retry later
→ 503 Retry-After: 2     storage unavailable; retry the same batch with backoff

GET /api/v1/query_range?query=sum by (code) (rate(http_requests_total{service="checkout"}[5m]))
                        &start=1764543600&end=1764547200&step=30s
Authorization: Bearer <SSO token>        X-Tenant: checkout      (must be a granted tenant)
→ 200 {"resultType": "matrix", "resolution": "raw", "partial": false,
       "result": [{"metric": {"code": "500"}, "values": [[1764543600, "0.4"], ...]}]}
→ 400 bad query;   422 {"error": "query would read 2.1M series; limit 100K"};   503 tenant queue full;   504 timeout

PUT /api/v1/rules/checkout/payments           If-Match: "v6"
{"rules": [{"alert": "CheckoutErrors", "expr": "sum(rate(http_requests_total{code=~\"5..\"}[5m])) / sum(rate(http_requests_total[5m])) > 0.02",
            "for": "5m", "labels": {"severity": "page"}, "route": "pagerduty:checkout"}]}
→ 202 {"version": "v7", "effective_within_s": 60}
→ 412 if another edit landed first;   400 if a query doesn't parse or its cost estimate is over the limit

GET  /api/v1/alerts?state=firing                       → 200 the active alert instances you can read
POST /api/v1/silences   Idempotency-Key: 3f1c…   {"matchers": {"service": "checkout"}, "ends_at": "...", "comment": "deploy"}
→ 201 {"silence_id": "s-912"}
```

- **Writes are idempotent by (series, timestamp).** An agent can resend a batch any number of times; a sample already stored with the same value is a no-op.
- **204 means durable, not yet queryable.** The sample is on 2 of 3 Kafka replicas, and it becomes queryable within 15 s.
- **The tenant comes from credentials, never the body.** The gateway maps the agent's mTLS identity to its tenant and overwrites any tenant label. A reader's token decides which tenants `X-Tenant` may name.
- **Partial success is explicit.** One bad label doesn't fail 2,000 good samples, and rejected samples are counted per reason so the team can see them.
- **Rule edits use optimistic concurrency** (ETag + `If-Match`), so two engineers can't silently overwrite each other.
- **Creating a silence takes an `Idempotency-Key`,** kept 24 hours per tenant, so a retried click doesn't create two silences.

---

## 4. High-Level Design

**Data flow, end to end:**
1. An agent scrapes local targets every 10 s, batches and compresses, and pushes to its region's cell.
2. The gateway authenticates, validates, enforces limits, and appends to Kafka by series hash.
3. Ingesters consume Kafka into an in-memory head, and cut a compressed 2-hour block to object storage.
4. A compactor merges blocks, removes duplicates, builds rollups and deletes expired data.
5. Queries read the head for recent data and blocks for older data. Rule evaluators run queries on a schedule and send alerts to Alertmanager, which pages.

**v1, the simplest version:** each service writes points straight into one Postgres table `points(series, ts, value)`; dashboards run `GROUP BY` over time ranges; a cron job checks thresholds every minute.

**What v1 gets right:** it's one box, SQL is familiar, and it works for a few hundred hosts.

**Where v1 breaks:**
- 1M inserts a second, each with an index update, is far beyond one primary, and every write is 16 B of data plus about 30 B of row overhead.
- A 1-hour panel over 2K series reads 720K rows; dashboards alone would need 940M row reads a second.
- Services block or drop data when the database is slow, which is exactly during incidents.
- The cron job dies with the database, so the monitoring goes blind with the thing it monitors.

**v2, built one requirement at a time.** Ingest is asynchronous (204 before the sample is queryable) because agents must never wait on storage. Queries are synchronous. Ingest is a stream; compaction and rollups are batch jobs, because they work on finished 2-hour blocks.
1. **Sending metrics.**
   - A **per-host agent** scrapes local `/metrics` endpoints (pull, so each target's health shows up as `up`) and **pushes** batches to the cell (so no central scraper has to reach every pod across networks). It batches every 5 s or 2,000 samples, compresses, and keeps a **1-hour disk buffer** for outages.
   - The **ingest gateway** checks the mTLS identity, validates names, labels and timestamps, applies per-tenant limits, and appends to **Kafka**, keyed by series hash. It returns 204 only after Kafka has the batch on 2 of 3 replicas.
   - **Ingesters** in two zones (A and B) each consume every partition and build identical **in-memory heads**: per-series chunks in Gorilla encoding, plus a label index. Every 2 hours they cut an immutable **block** to object storage.
2. **Querying and graphing.**
   - The **query frontend** splits a range by day, serves finished days from a **results cache**, queues per tenant fairly, and enforces limits.
   - **Queriers** fan out to ingesters for the last 3 hours and to **store gateways** for older blocks, merge, drop zone duplicates and evaluate PromQL.
   - A **compactor** merges 2-hour blocks into daily ones, removes zone duplicates, writes **5-min and 1-hour rollups**, and deletes expired blocks whole.
3. **Alerting.**
   - **Rule evaluators**, two copies in different zones, run every rule group on schedule through a **separate rule-query pool**, so a dashboard storm can't delay a page.
   - Both copies send firing alerts to an **Alertmanager** cluster (3 replicas), which groups, deduplicates, applies silences and notifies PagerDuty and Slack.
   - **Recording rules** write their results back through the gateway as new series, so expensive dashboard queries become cheap reads.

**Write and storage path (one regional cell)**

```mermaid
flowchart LR
    SVC["Services: /metrics"] -->|scrape every 10 s| AG["Agent: batch, compress, 1 h disk buffer"]
    AG -->|push over mTLS| GW["Ingest gateway: auth, validate, limits"]
    GW -->|key = series hash| K[["Kafka: samples, 32 partitions, 24 h"]]
    K --> IA["Ingesters, zone A: head + checkpoints"]
    K --> IB["Ingesters, zone B: head + checkpoints"]
    IA -->|2 h blocks| OS[("Object storage: blocks and rollups")]
    IB -->|2 h blocks| OS
    CP["Compactor: merge, dedupe, roll up, expire"] <--> OS
```

**Read and alert path**

```mermaid
flowchart LR
    UI["Grafana dashboards"] --> QF["Query frontend: split by day, cache, fair queue"]
    QF <--> RC[("Results cache")]
    QF --> Q["Queriers"]
    Q --> ING["Ingesters: last 3 h"]
    Q --> SG["Store gateways: older blocks"]
    SG --> OS[("Object storage")]
    EV["Rule evaluators: 2 copies"] --> RQ["Rule queriers: separate pool"]
    RQ --> ING
    RQ --> SG
    EV -->|firing alerts| AM["Alertmanager: 3 replicas"]
    AM --> PD["PagerDuty, Slack"]
    EV -->|recording-rule results| GWR["Ingest gateway"]
```

### 4.1 Clients
- **Agents** (one per host, a DaemonSet on Kubernetes) find targets through service discovery, scrape locally and push to their own region's cell through a zone-aware load balancer, so most traffic stays in the agent's AZ. They retry with exponential backoff and jitter, and when the 1-hour buffer fills, they drop the oldest data first and count what they dropped.
- **Short-lived jobs** (batch, cron) push their final values directly through the agent's local endpoint before exiting, since there's nothing left to scrape.
- **Grafana and the API** reach a global query endpoint through geo-DNS. Most dashboards are per region and go to that region's cell; a global dashboard fans out to all three cells.
- **No CDN:** every response is per tenant and changes every few seconds; the results cache (4.4) does that job.

### 4.2 App Servers
- **One self-contained cell per region:** gateway, Kafka, ingesters, store gateways, compactor, queriers, evaluators and Alertmanager. A region's metrics never depend on another region.
- **Gateways, frontends and queriers hold no state** and sit behind Layer-7 load balancers (HTTP/2, so requests can be routed and limited per tenant).
- **Ingesters hold state, but it's disposable.** Each ingester owns a set of Kafka partitions in its zone: 4 ingesters per zone per cell, 8 partitions each. Its head can always be rebuilt from Kafka.
- **Compaction and recording rules** each need one owner at a time, so they take leases in etcd (6.3). Alert rules deliberately don't: both evaluators run every rule.
- **Not microservices for their own sake:** the components map to different scaling needs. Ingest scales with samples, queriers with reads, store gateways with history.

### 4.3 Database

| Store | Key | Holds | Why |
|---|---|---|---|
| Kafka `samples`, per cell | series hash → 32 partitions | Compressed sample batches, 24 h, 3 replicas | Absorbs bursts; replayable; ordered per series. **Source of truth for the last 24 h** |
| Ingester head (memory + local checkpoint) | series ID | Last ~3 h of chunks; inverted index label → series IDs | Fast appends and fresh reads |
| Object storage blocks | tenant / resolution / time range | Immutable compressed chunks, a label index, `meta.json` with format version | **Source of truth after 2 h.** Cheap, 11 nines of durability |
| Rollup blocks | same, resolution 5m or 1h | min, max, sum, count per step; counters as reset-aware increases | Long ranges without scanning raw data |
| Postgres (per cell, plus a replica) | tenant, rule group | Rule groups with versions, silences, tenant limits and grants | Small, transactional config |
| etcd | lease name | Compactor and recording-rule leases with epochs | Strongly consistent ownership |

- **Model around the queries:** almost every query is "these label matchers, this time range". The inverted index turns matchers into series IDs, and time-partitioned blocks turn the range into a few files. Nothing ever needs a join.
- **Append-only and immutable:** samples are never updated, and blocks are never edited, only replaced by compaction. That's what makes replicas, caches and replays simple.
- **Partitioning:** series hash spreads every tenant's series over all partitions, so there's no hot partition. 32 partitions per cell is about 10× today's need, so growth means adding ingesters, not repartitioning.
- **Transaction boundaries:** there are no multi-series transactions. The unit of atomicity is one Kafka batch append, and every sample in it is independent.
- **Lifecycle:** blocks are partitioned by time, so retention is "delete the files older than X", never a row-by-row delete.
- **Schema evolution:** the remote-write protobuf is versioned; blocks carry a format version in `meta.json`; rollups carry a rollup version in their path (6.2), so a new version can be built next to the old one.

### 4.4 Cache
- **Results cache** (memcached): key = tenant + query + step + day. Finished days never change, so they're cached for 7 days. The last 10 minutes are always recomputed, because late samples can still arrive. Working set: about 50 GB per cell.
- **Chunk and index caches** in front of object storage, so repeated dashboard loads don't hit S3.
- **Frontend coalescing:** identical queries in flight share one execution. In an incident, 200 people opening the same dashboard cost one query per panel.
- **Why memcached:** a pure, evictable cache with no persistence. Losing it only costs CPU (4.4, 5.4).

---

## 5. Deep Dives

**How each non-functional requirement is met**

| Requirement (target) | How it's achieved | Where | Proved by |
|---|---|---|---|
| Ingest scale (1M/s steady, 2M/s catch-up, 10M series) | Agents batch; Kafka keyed by series hash; ingesters shard by partition | 4, 5.2 | Catch-up load test at 2M/s (5.1) |
| Freshness and alert latency (15 s; 60 s) | Streaming ingest; 15 s evaluation for paging rules; a separate rule-query pool | 5.2 | End-to-end canary series and synthetic alert in every cell (6.5) |
| Query latency (1 s for 1 h; 5 s for 30 days) | Results cache; split by day; rollups; limits; hedged fan-out | 4.4, 5.2 | Load test at 5× dashboard QPS (5.1) |
| Availability and durability (99.99% alerting; 99.95% ingest; 99.9% dashboards; no lost samples) | Cells per region; agent buffers; Kafka `acks=all`; two ingester zones; two evaluators | 5.2, 5.5, 7 | AZ and zone drills; acknowledged-sample audit (6.5) |
| Consistency (stored once; 15 s lag; no missed page) | Idempotent (series, timestamp) appends; deterministic replay; dedupe at Alertmanager | 5.2, 5.3 | Duplicate and replay tests (5.1); zone reconciliation (6.5) |
| Security and isolation | mTLS identity → tenant; read grants; per-tenant rate, series and query limits | 6.1 | Limit-rejection metrics; penetration tests |
| Cost (under $5 per 1,000 active series) | Compressed blocks on object storage; results cache; zone-aware traffic | 6.6 | Monthly cost per 1,000 active series |

#### Ingest scale: 10M active series, 1M samples/s steady, 2M/s while catching up
- **Nothing on the write path is shared across series.** Gateways are stateless, Kafka is keyed by series hash, and each ingester owns its partitions.
- **The settings that matter:** agents flush every 5 s or 2,000 samples; gateways batch per partition with `linger.ms=5` and zstd compression; 32 partitions per cell.
- **Headroom, per cell:**
  - Kafka: 10 MB/s steady, 20 MB/s catching up, against well over 100 MB/s for 3 brokers.
  - Ingesters: 4 per zone, each about 85K samples/s steady and 170K/s while catching up. A TSDB head appends hundreds of thousands a second per core, so CPU isn't the limit; memory is: about 7 GB of head each on 32 GB hosts.
  - The first limit is ingester memory, at a bit over 2× today's series (16 GB of head, half of a 32 GB host). Adding ingesters is a rebalance, not a migration (5.2).
- **Under overload:** samples wait in Kafka and freshness degrades; nothing is lost. Per-tenant limits return 429 before shared capacity runs out.
- **Proved by:** a 30-minute test at 2M samples/s per cell, with no loss and lag back under 15 s within 10 minutes.

#### Freshness and alert latency: queryable within 15 s; a page within 60 s
- **Queryable within 15 s, at p99:**

| Hop | p99 |
|---|---|
| Agent waits to flush its batch | 5 s |
| Agent → gateway → Kafka, `acks=all` across 3 AZs | 50 ms |
| Kafka → ingester head (fetch wait 100 ms, plus processing) | 0.5 s |
| **Total** | **about 5.6 s**, leaving 9 s of margin for catch-up |

- **A page within 60 s,** counted from the moment the condition has held for `for`:

| Hop | p99 |
|---|---|
| The next scrape sees the condition | 10 s |
| Queryable (above) | 5.6 s |
| Waiting for the next evaluation, paging rules every 15 s | 15 s |
| Evaluation query on the rule-query pool | 0.5 s |
| Alertmanager `group_wait` for a new alert group | 10 s |
| PagerDuty to the phone (external) | 5 s |
| **Total** | **about 46 s** |

- **The budget changed the design:** with the default 60 s evaluation interval, the total is about 91 s and misses the target. So paging rules run every 15 s, and other rules every 60 s.
- **Under overload:** rule queries have their own pool and never queue behind dashboards. If ingestion lags, evaluators evaluate only up to the ingested watermark, so a lag looks like "late", not like "no data" (5.3).
- **Proved by:** a canary series in each cell that steps from 0 to 1 every 10 minutes, with a synthetic paging rule that measures scrape-to-page time.

#### Query latency: 1 h dashboards within 1 s, 30-day ranges within 5 s
- **The budget for a 1-hour panel over 2K series, at p99:**

| Step | p99 |
|---|---|
| Token and tenant check | 2 ms |
| Frontend: cache lookup for all but the last 10 min; fair-queue wait | 25 ms |
| Querier fan-out to 4 ingesters (one zone): index lookup, decode 2K series × 60 points | 50 ms, hedged to zone B after 50 ms |
| Merge with the cached part, PromQL, serialize | 30 ms |
| **Total** | **about 110 ms**; a full cache miss (720K samples) is still under 400 ms |

- **A 30-day panel:** the step is about 45 min, so it reads 5-min rollups: 2K series × 8,640 points = 17M samples. The frontend splits it into 30 day-queries in parallel. Each takes about 600 ms at p99, mostly fetching chunks from object storage on a cache miss. Older days are usually cached. **About 1.5 s at p99, under 5 s.**
- **Percentiles stay correct across rollups:** histograms are counters per bucket, so they sum across series and time. A p99 is computed at query time from the summed buckets, never by averaging p99s.
- **Limits protect everyone:** at most 100K series and 500M samples per query, a 2-minute timeout, and per-tenant concurrency. A query over the limit gets a 422 with the reason.
- **Proved by:** a load test at 5× normal dashboard QPS, with real dashboard queries, measuring p99 at the frontend.

#### Availability and durability: 99.99% alerting, 99.95% ingest, 99.9% dashboards; no acknowledged sample lost
- **Allowed downtime a month:** about 4.3 min for alerting, 22 min for ingestion and 43 min for dashboards.
- **Alerting has no single point of failure:** two evaluators in different zones run every rule; Alertmanager has 3 replicas that gossip; PagerDuty dedupes by alert key. A dead evaluator costs nothing, because the other one is already evaluating.
- **Durability starts at the 204:** `acks=all`, `min.insync.replicas=2`, replicas in 3 AZs, and unclean leader election off. Before the 204, the agent's disk buffer holds the data.
- **After Kafka, everything is replayable:** ingesters checkpoint their head with its Kafka offset every 15 min and replay from there. Blocks reach object storage within 2 h, and Kafka keeps 24 h, so an upload can fail for 22 hours before anything is at risk.
- **Ingestion degrades before it fails:** with Kafka down, gateways return 503 and agents buffer for up to an hour. Measured from the agent, an outage under an hour loses nothing.
- **Dashboards degrade:** if zone A's ingesters are down, queries read zone B. If a cell is unreachable, a global dashboard returns the other cells with `partial: true`.
- **Monitoring the monitor:** a separate, small meta-monitoring stack in another region watches every cell. An always-firing "watchdog" alert feeds an external dead man's switch, which pages if the heartbeat stops (6.5).
- **Proved by:** quarterly drills that kill an AZ, an ingester zone and an evaluator, checking page latency and that no acknowledged sample is missing.

#### Consistency: each sample stored once; reads lag by at most 15 s; no missed page
- **Stored once:** the identity is (series, timestamp). The head accepts a timestamp only once per series. The same value again is a no-op (a retry); a different value is rejected and counted as a conflict, first write wins.
- **The two zones agree:** both consume the same partitions in the same order, so their heads, and their blocks, hold the same samples. The compactor merges the two zones' blocks into one.
- **Reads are eventually consistent,** bounded by the 15 s freshness target. Every response says which resolution it used.
- **Alerts prefer a duplicate to a miss:** both evaluators send every alert; Alertmanager and PagerDuty collapse them by the alert's fingerprint.
- **Proved by:** a fuzz test that duplicates, delays and reorders batches and checks the stored series; the nightly zone reconciliation (6.5).

#### Security and isolation: only agents write, only into their own tenant
- **Who writes:** agents with short-lived mTLS certificates (SPIFFE IDs) mapped to a tenant at the gateway. The tenant label in a request is ignored.
- **Who reads:** SSO tokens with read grants per tenant. Rule edits and silences are authorized per tenant and audited.
- **No noisy neighbors:** per-tenant limits on samples/s, active series, series per metric, and query concurrency (6.1).
- **Data protection:** TLS everywhere; object storage encrypted with KMS keys; drop rules strip labels that look like emails or tokens.
- **Proved by:** limit-rejection metrics per tenant, and penetration tests of the push and query APIs.

#### Cost: under $5 a month per 1,000 active series
- **Price every line, then cut the ones that dominate.** Today's design comes to about $2.35 per 1,000 series, and cross-AZ traffic is the biggest single line (6.6).
- **The choices that keep it low:** compressed blocks on object storage instead of replicated disks; a results cache instead of more queriers; agents that send to their own AZ.
- **Proved by:** a monthly cost report per 1,000 active series, per tenant.

### 5.1 Test Cases
- **The same batch pushed twice,** or replayed from Kafka, stores each sample once.
- **A sample 59 minutes old** is accepted; 61 minutes old is rejected and counted. One 10 min in the future is rejected.
- **An ingester killed mid-consume** replays from its checkpoint, and its head matches zone B's sample for sample.
- **A counter reset** (the process restarts and the counter drops to 0): `rate()` and the 5-min rollup both report the true increase, within 1% of the raw data.
- **Alert timing:** a condition true for 4 min 50 s doesn't page with `for: 5m`; at 5 min it pages once, even with both evaluators running; it resolves when the condition clears.
- **An evaluator killed** during an incident: the page still goes out within 60 s.
- **Limits:** a tenant that suddenly creates 1M series gets new series rejected at its limit, while its existing series keep flowing.
- **Load:** 2M samples/s for 30 minutes with nothing lost; 5× dashboard QPS with dashboard p99 under 1 s and page latency unchanged.

### 5.2 Core Component Breakdown & Data Flow

**Writing a batch, including a lost acknowledgment and a crash**

```mermaid
sequenceDiagram
    participant A as Agent
    participant G as Ingest gateway
    participant K as Kafka partition 7
    participant I as Ingester zone A
    A->>G: push batch b1 (2,000 samples)
    G->>K: produce, acks=all
    K-->>G: stored on 2 of 3 replicas
    G--xA: 204 lost (timeout)
    A->>G: retry b1 after backoff
    G->>K: produce again
    K-->>G: stored
    G-->>A: 204
    K->>I: b1, then b1 again
    I->>I: append b1 to the head
    I->>I: same series, timestamp and value: no-op
    Note over I: crash and restart
    I->>I: load checkpoint at offset 41,000
    K->>I: replay from offset 41,000
    I->>I: replayed samples are no-ops, head identical to zone B
```

- **Write trace:** the agent pushes → the gateway authenticates, validates and checks limits → it computes each series ID and partition, produces to Kafka, and waits for `acks=all` → 204. The ingester consumes, appends to the head, and the sample is queryable. There's **no dual write**: the gateway writes only to Kafka, and everything after it derives from Kafka.
- **Read trace:** Grafana → frontend (auth, split by day, cache lookup, coalescing, fair queue) → queriers → ingesters for the last 3 h, store gateways for older blocks → merge and dedupe by series → PromQL → cache the finished days → response.
- **Ordering:** Kafka orders samples per partition, so per series. The head accepts out-of-order samples for up to 1 hour, in a separate out-of-order chunk that merges at block time.
- **Checkpoints and replay:** an ingester commits its Kafka offset only together with a head checkpoint, so a restart replays at most 15 minutes. Replaying faster than real time takes 1-2 minutes, while zone B serves queries.
- **Backpressure:** Kafka absorbs lag, so the gateway doesn't slow down when ingesters fall behind. It only pushes back with 429 (tenant limits) or 503 (Kafka unavailable), and agents buffer on disk.
- **Rebalancing:** partitions per cell are fixed at 32. Adding an ingester moves some partitions to it: it replays them from the last checkpoint before it serves, and the old owner keeps serving until then.

**Getting data in: the options**

| Option | Verdict | Why |
|---|---|---|
| Services write straight to the database | Bad | Couples every service to storage health; overload spreads |
| Central scrapers pull from every target | Good | Simple target health (`up`); but scrapers must reach every pod across networks and NAT, and the scraper fleet is a shared failure point |
| Push from client libraries | Good | Works for short-lived jobs; but no health signal and no local buffering |
| **Agent scrapes locally and pushes through Kafka (chosen)** | Great | Pull's health signal and push's reach; local buffer, durable log, replay |

**Storing samples: the options**

| Option | Verdict | Why |
|---|---|---|
| A relational row per sample | Bad | About 50 B a sample with indexes; slow aggregates |
| Wide-column store (Cassandra) | OK | Scales writes; poor compression; label queries need extra indexes |
| **Head + immutable compressed blocks + inverted label index (chosen)** | Great | About 1.5 B a sample, sequential writes, block pruning by time and label |

**Rollups and retention:** the compactor reads each finished day and writes 5-min and 1-hour blocks holding min, max, sum and count per step. Counters store reset-aware increases, and histograms keep per-bucket counts, so `rate` and percentiles still work. The frontend picks the coarsest resolution that's no coarser than the step. Expiry deletes whole blocks.

**Alert evaluation: the options**

| Option | Verdict | Why |
|---|---|---|
| One evaluator | Bad | It dies, pages stop |
| A leader with a lease | OK | One active evaluator; a failover gap of one lease timeout (about 30 s) of missed evaluations |
| **Two evaluators, dedupe at Alertmanager (chosen)** | Great | No gap; a duplicate is collapsed by fingerprint, and a duplicate is cheaper than a missed page |

- **Alert state survives restarts:** each evaluator writes each alert's "active since" time as a series, and restores it on start. Without that, every restart would restart every `for` timer.
- **Notifications are at-least-once:** Alertmanager retries delivery, and PagerDuty dedupes by the alert key.

### 5.3 Edge Cases
- **Ingestion lags behind:** an `absent()` or "rate dropped to 0" rule would fire on data that is only late. Evaluators evaluate up to the ingested watermark of the partitions they read, and an "ingest lagging" alert pages the platform team instead.
- **A retry after an ambiguous timeout** is safe: samples are idempotent by (series, timestamp).
- **Out-of-order samples within an hour** are accepted; older ones are rejected and counted per tenant, so a broken agent shows up on a dashboard.
- **A poison batch** (it doesn't decode) is skipped by the ingester, logged, and copied to a dead-letter topic with its offset. One bad batch never stalls a partition.
- **The same timestamp, a different value** (two agents scraping the same target): first write wins, and the conflict count shows the duplicate scrape config.
- **A thundering herd** on one dashboard during an incident: frontend coalescing and the results cache turn it into one query per panel.

### 5.4 Cache
- **Invalidation:** none needed for finished days, because blocks are immutable. The last 10 minutes are never cached.
- **TTLs and eviction:** results 7 days, LRU; chunks and index headers LRU, sized to keep the last 2 days of blocks hot.
- **Stampede:** coalescing in the frontend; only one querier fetches a given chunk at a time.
- **Losing the cache:** queries recompute and S3 GETs rise. Store gateways cap concurrent fetches, so a cold cache makes dashboards slower, not the storage overloaded. Rule queries hit mostly ingesters and are unaffected.

### 5.5 CAP Theorem

| Operation | During a partition |
|---|---|
| Ingesting a sample | **Consistent at the server:** a gateway that can't reach 2 Kafka replicas returns 503 rather than accept without durability. **Available from the agent's view,** which buffers for an hour |
| Querying | **Available, possibly stale or partial:** reads either zone, and a global query returns the reachable cells with `partial: true` |
| Evaluating alerts | **Available:** both evaluators keep evaluating on what they can read. The cost is possible duplicate pages, deduped downstream |
| Sending notifications | **Available:** the Alertmanager replicas on both sides may each notify; PagerDuty dedupes by key |
| Editing rules and silences | **Consistent:** Postgres primary only; edits fail during a partition, and evaluators keep running the last rules they loaded |

**Without a partition,** the trade is latency against freshness: caching the last 10 minutes would make dashboards faster, but could hide late samples, so we don't.

### 5.6 Trade-offs

| Choice | Instead of | What we gave up |
|---|---|---|
| Agent scrapes locally, pushes to the cell | Central pull | An agent on every host to roll out and keep healthy |
| Kafka in front of ingesters | Gateways replicating straight to 3 ingesters | A Kafka cluster per cell, and about 0.5 s more latency |
| Two full ingester zones | One zone plus Kafka replay | Twice the ingester memory; a single zone would blind queries and rules for minutes on every restart |
| Purpose-built blocks | A general database | Building and running a storage engine (or adopting Mimir, Cortex, Thanos or M3) |
| Downsampled history | Raw forever | Detail older than 15 days; a spike shorter than 5 min survives only as max |
| Histograms for percentiles | Raw latencies | Accuracy limited by bucket edges |
| Cells per region | One global backend | Cross-region dashboards fan out to 3 cells |
| Two evaluators, dedupe | One leader | Duplicate evaluations and notifications to collapse |

**When I'd revisit:**
- **Kafka:** if ingest dropped to a few hundred thousand samples a second per cell, gateways replicating straight to ingesters would be simpler and cheaper.
- **Two ingester zones:** if alerting could accept a few minutes of blindness per restart, one zone plus Kafka replay halves ingester memory.
- **Cells per region:** if most dashboards became global, a global query cache in front of the cells would earn its place.

---

## 6. Staff+ Deep Dives

These are hints for going past a working design. Pick the two or three topics the interviewer leans toward and expand from the cues.

### 6.1 Abuse, fraud and fair play
**Protects:** security and isolation, and cost.
- **The real abuse is accidental:** a deploy that adds `user_id` or `request_id` as a label passes every check and creates millions of series. Rate limits don't catch it, because the sample rate barely changes.
- **Cap the expensive dimension:** active series per tenant (default 500K) and per metric (50K). Beyond the cap, new series are rejected and existing ones keep flowing, and the team gets an alert with the offending label.
- **Detect it statistically:** watch series churn per tenant against peers of the same size, so a label that grows slowly toward the cap is flagged before it hits.
- **Expensive queries:** per-query series and sample limits, per-tenant concurrency, and a blocklist for query fingerprints that crashed a querier.
- **Act in steps:** warn the team at 80% of its limit, then reject new series, then drop the offending label with a relabel rule. A team asks for a higher limit through a reviewed request, which is the appeal.
- **Attacks on the pager itself:** a stolen agent identity could write fake healthy values, and a stolen user token could add a silence. Agent certificates are short-lived and write-only; silences are authorized, audited and capped in length.

### 6.2 Product features with distributed consequences
**Protects:** consistency, and freshness and alert latency.
- **Aggregate on the agent or the server?** Pre-aggregating on agents saves bandwidth, but loses per-pod detail and spreads logic across 10K hosts. Keep it on the server, as recording rules.
- **SLO burn-rate alerts:** a 30-day error ratio evaluated every minute would scan a month of raw data. Recording rules keep 5-min error and total counts, and the burn-rate rule sums those.
- **Silences and maintenance windows** live in Alertmanager and replicate by gossip. A silence that expires mid-incident re-pages, so warn before expiry.
- **Editing a rule's query** changes its fingerprint: the old alert resolves and a new one starts pending, so its `for` timer restarts. Say so in the editor.
- **Changing rules on live data:** a bug in rollups, such as wrong counter-reset handling, is fixed by rebuilding the rollups from raw blocks into a `v2` path, diffing them against `v1`, and switching the frontend with one config flag. Raw data is kept 15 days, so older rollups can only be rebuilt from older rollups. That limit is worth saying out loud.

### 6.3 Rebuilding state vs. safely taking over ownership
**Protects:** availability and durability, and consistency.
- **Rebuilding is easy:** an ingester head rebuilds from its checkpoint plus Kafka in 1-2 minutes, and zone B serves meanwhile.
- **Make the data idempotent, and a zombie is harmless:** an ingester that lost its partitions but still uploads a block only uploads samples identical to the new owner's. The compactor merges duplicates. No fencing needed.
- **Recording rules need one owner:** two writers would produce conflicting samples at the same timestamp. A lease in etcd with an epoch; the gateway rejects recording-rule samples tagged with an older epoch.
- **The compactor needs fencing for deletes:** order the steps as: upload the new block, mark the old blocks for deletion, delete only after 12 hours. A zombie compactor can't delete data a reader still needs.
- **The input outlives the owner:** the agent buffer holds 1 hour and Kafka 24 hours. If a whole region is lost, its unflushed data goes with it: an RPO of up to 2 hours for that region's metrics, which are about a region that's gone anyway.
- **Failover stays manual for cells:** a region's metrics live in that region, so there's nothing to fail over to; meta-monitoring pages a human. Within a cell, zone B is already serving, so nothing has to be promoted.
- **Chaos tests:** kill an ingester mid-replay, partition one evaluator from Alertmanager, run two compactors, and drop an AZ during a catch-up burst.

### 6.4 Corner cases
**Protects:** consistency.
- **Counter resets:** treat any decrease as a restart from 0. Rollups store increases, never raw values.
- **Staleness:** a series that stops reporting disappears from graphs after 5 min, instead of repeating its last value. Alert on `absent()` or `up == 0`.
- **Flapping at a threshold:** `for` durations plus `keep_firing_for`, so a value hovering at 0.02 doesn't page and resolve every minute.
- **Clock skew on a host:** samples more than 10 min in the future are rejected, and an alert fires on agent clock offset. Everything is stored in UTC.
- **Counters above 2^53** lose precision as floats: use `rate`, never raw differences, on huge counters.
- **A secret leaked into a label:** delete with a tombstone, then rewrite the affected blocks in compaction. Caches expire within 7 days.
- **The invariant behind all of these:** a sample is identified by (series, timestamp), and the first write wins.

### 6.5 Production readiness
**Protects:** availability and durability, and freshness and alert latency.
- **SLOs with error budgets** for page latency, ingestion freshness and query p99, per cell, alerting on fast and slow burn. **Tune rules from real data:** log every page and whether it was acknowledged, review rules that page and auto-resolve unacknowledged, and revisit `for` durations, scrape intervals and limits each quarter.
- **Probes, and monitoring the monitor:** a canary series and a synthetic paging rule in every cell measure scrape-to-page time; a meta-monitoring stack in another region watches every cell; an always-firing watchdog alert feeds an external dead man's switch.
- **Reconciliation:** nightly, compare zone A and zone B blocks by sample count per series, and Kafka offsets consumed against samples stored.
- **Bad data and kill switches:** reject a bad agent build at the gateway by its version string, and delete its time range with a tombstone. Under overload, shed non-critical dashboards first, stretch non-paging rules to 5 min, or freeze new series for a tenant.
- **Deploys and draining:** roll ingesters one zone at a time. Before stopping, an ingester writes a checkpoint and commits its offset, so its replacement replays seconds, not hours. Shadow a new query engine on live queries and diff the results; ship to a canary cell first.
- **Spikes, launch and drills:** pre-scale ingesters from the launch calendar and load-test at twice the last peak. Launch dark by dual-writing from the existing Prometheus servers and diffing query results before moving dashboards. Run quarterly game days with page latency as the pass criterion.
- **The agent's view during recovery:** sending, buffering, then dropping oldest, each exposed as a metric. Dashboards show "data delayed", never a flat zero.

### 6.6 Cost (COGS)
**Protects:** cost.
- **Price it:** about $23.5K a month at US on-demand list prices for 10M series, or **$2.35 per 1,000 active series**, under the $5 target.
- **Cross-AZ traffic is the biggest line,** not storage: about 120 MB/s fleet-wide for producing to Kafka, Kafka replication and consumers in other AZs, about $6.3K a month. Rack-aware consumers that read their local replica, and zstd on Kafka batches, cut it to about $2.1K.
- **Compute is the rest:** ingesters $4.4K, queriers $5.6K, Kafka brokers $2.3K, store gateways and compactors $2.2K. One-year reservations cut about 35%, roughly $6K.
- **Storage is tiny:** about 4 TB in object storage, about $90 a month, plus about $200 in requests.
- **Turned down:** dropping zone B ingesters (saves $2.2K, but every restart blinds rules for minutes, breaking 99.99% alerting) and dropping Kafka (saves $2.3K, but loses replay and burst absorption, and needs triple-replicated ingesters, +$4.4K).
- **Result:** about $13K a month, or $1.30 per 1,000 active series. Optimize further once real traffic confirms the 30 B-per-sample wire size, the biggest assumption behind the transfer line.

---

## 7. Bottlenecks & Fault Tolerance

**At 10 times the load** (100M series, 10M samples/s, 13K dashboard queries/s), the bottlenecks arrive in this order:
1. **Ingester memory** comes first: about 270 GB of head per zone per cell (800 GB fleet-wide), against 7 GB per ingester today. Move ingesters to 128 GB hosts first: 4 per zone per cell then hold it at about half their memory. Beyond that, add ingesters, up to 32 per zone per cell, which the 32 partitions were sized for. Series churn also grows the head, so tighten per-tenant churn limits.
2. **Query fan-out** comes next: every tenant query touches every ingester, and tail latency grows. Shuffle-shard each tenant onto a subset of partitions, and shard large queries by series across queriers.
3. **Compaction and index size:** a day's index for 100M series is tens of GB. Split compaction by shard, and shard store gateways by block.
4. **Kafka** is still fine at 100 MB/s per cell, but 24 h of it is 26 TB with 3 copies. Add brokers or cut retention to 12 h.

**Vertical, then horizontal:** stateful ingesters scale up first, because fewer, bigger heads mean less query fan-out. Everything stateless scales out from the start.

A short burst, like agents catching up, is absorbed by Kafka and agent buffers: freshness degrades, nothing is lost. Before new capacity is ready, dashboards for non-critical tenants are shed first, rules never.

| Failure | Impact | Response |
|---|---|---|
| A monitored host dies | Its series stop | `up == 0` and `absent()` alerts fire, which is the point |
| A gateway instance dies | In-flight pushes fail | Load balancer reroutes; agents retry the same batch |
| A Kafka broker or AZ dies | None | 3 replicas; an acknowledged batch is on at least 2 |
| An ingester dies | None for queries | Zone B serves; the replacement replays from its checkpoint |
| Object storage errors | Uploads and old queries slow | Uploads retry for up to 22 h; recent data still served from heads |
| The cache is lost | Dashboards slower | Recompute; store gateways cap fetch concurrency |
| An evaluator dies | None | The other evaluator already runs every rule |
| PagerDuty is down | Pages delayed | Alertmanager retries and falls back to a second route (SMS and Slack) |
| A region goes down | That cell is gone | Meta-monitoring in another region pages; agents buffer 1 h |
| The gateway load balancer or its DNS name fails | Pushes fail | Agents fail over to a second endpoint and buffer meanwhile |

**Backups:** Kafka copies and two ingester zones are replication, not backups. Object storage holds the backups: a versioned bucket with 7-day delete protection, and a monthly test that answers a day of queries from blocks alone. RPO is 0 and RTO under 5 min for an ingester; up to 2 h of RPO for a lost region (6.3).
**Security:** mTLS agent identity → tenant; SSO read grants; per-tenant limits; audited rule edits and silences; KMS-encrypted blocks.
**Monitoring:** scrape-to-page canary, ingester Kafka lag, rejected samples per reason and tenant, active series per tenant, query queue time, and the dead man's switch.
**Rollout:** a canary cell first; ingesters one zone at a time; feature flags for engine changes; automatic rollback on canary freshness or page latency.

**Recap:** agents and Kafka turn outages into delay instead of loss. Idempotent (series, timestamp) appends make every replay and duplicate harmless, so ingesters are disposable. Compressed blocks on object storage make 13 months cheap. Alerting runs on its own path with two evaluators. **The main bottleneck** is ingester memory as series grow. **The main trade-off** is paying for two full ingester zones and a Kafka cluster per cell to keep monitoring working during the incidents it exists for.

---

## Appendix: Interview Delivery

- **Timing:** about 5 min on requirements, 2 on entities, 5 on the API, 5 on the data flow, 10-15 on the high-level design, 10-15 on deep dives (ingest, storage and alerting), and 5-10 on Staff+ topics if the level calls for it.
- **Opening (30 s):** "We're collecting metrics from 10K hosts, about 1M samples a second, storing 13 months cheaply, and paging within a minute. The hard parts are a write-heavy append path that can't lose data, a storage layout about 10× smaller than rows, cardinality blowups, and alerting that works during the outage. What metric types, how much history, how late can data be, and how fast must a page go out?"
- **v1 → v2:** start with services writing to Postgres and a cron checker. Name the breaks: 1M inserts a second, 940M row reads for dashboards, and a monitor that dies with the database. Then add agents with buffers, Kafka, ingesters with a head and blocks, a results cache, and a separate alerting path.
- **Invite input:** "Is a 15 s freshness target enough, or do some teams need sub-second?" "Can I assume teams accept per-tenant series limits?" "Do we need cross-region dashboards often enough to justify a global query layer?"
- **Push back:** "I don't want one global backend; monitoring that depends on cross-region links goes blind when we need it most." And: "Raw data forever isn't worth it; nobody needs 10-second resolution from last year."
- **Likely follow-ups:**
  - *Traffic grows 10×?* Ingester memory breaks first; add ingesters into the existing 32 partitions, then shuffle-shard tenants.
  - *An agent retries after a timeout?* Samples are keyed by (series, timestamp), so the resend is a no-op.
  - *How do you get p99 latency across 1,000 pods?* Sum histogram buckets, then compute the quantile; never average p99s.
  - *Ingestion falls behind; do alerts fire falsely?* Evaluators stop at the ingested watermark, and a separate alert reports the lag.
  - *Push or pull?* Pull locally for health, push to the backend for reach and buffering.
  - *Who monitors the monitor?* Meta-monitoring in another region, and an external dead man's switch.
- **References:**
  - Facebook's Gorilla paper (VLDB 2015) introduced delta-of-delta timestamps and XOR'd floats, about 1.37 bytes a sample.
  - The Prometheus TSDB documentation describes the 2-hour head block, write-ahead log and compaction this layout follows, and warns against unbounded label values.
  - Google's SRE book chapters on monitoring describe rule-based alerting from time series (Borgmon).
  - A mis-solve: AWS's summary of the December 2021 us-east-1 event says the network congestion also impaired its own monitoring data, slowing diagnosis. The lesson applied: keep monitoring outside the failure domain it watches.
- **A past-project pattern to relate:** any pipeline where a durable log made workers stateless and replayable, so recovery was "restart and replay" rather than repair by hand.
- **Questions for the team:** How do you handle cardinality limits with product teams today, enforced or advisory? What was the last incident where monitoring itself failed, and what changed after?
- **Level:** this answer targets Staff. Mid-level is a working agent, database, dashboard and alert loop. Senior adds Kafka buffering, the TSDB layout, rollups and a results cache. This answer goes further on idempotent appends that make every node disposable (5.2, 6.3), alerting that survives its own failures (5.2, 6.5), cardinality governance (6.1), and pricing the system (6.6).
- **Patterns used:** scaling writes (batching, a durable log, sharding by series hash); scaling reads (results cache, coalescing, recording rules as precomputation); contention (one owner with leases and epochs for compaction and recording rules); long-running work (compaction jobs with leases).
- **Concept checklist:** sync queries vs. async ingestion; stream ingest vs. batch compaction; consistency per operation (5.5); idempotent retries under at-least-once delivery; store chosen by access pattern; time and series partitioning; schema and rollup versioning; caching with invalidation by immutability; where the bottleneck moves next (7); replication vs. backups (Kafka and two zones vs. object storage); safe rollout (one zone at a time, canary cell).
