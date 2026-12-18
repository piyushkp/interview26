# Robinhood System Design Summary: Live Streaming Prices & Trade Execution

## 1. Functional Requirements

* **Users/Clients should be able to place, cancel, and track equity orders in real time:** Submit orders (with idempotency), pass pre-trade buying-power/risk checks, route to external venues (FIX/TCP), and receive live execution status (`ACK`, `PARTIAL_FILL`, `FILLED`, `REJECTED`).

* **Users/Clients should be able to stream live stock prices:** Subscribe over WebSockets (`WSS`) to coalesced NBBO quotes, last trade prices, and trading halt states for any ticker.

* **Users/Clients should be able to view multi-timeframe price charts:** Fetch historical OHLCV bars (`1m`, `5m`, `1h`, `1d`, `1w`, `1y`) and stitch the live forming candle smoothly on the client.

## 2. Non-Functional Requirements

* **Scale:** 15M DAU, 2.5M peak concurrent users at 09:30 ET, 8M orders/day ($\sim 4\text{K–}8\text{K}$ peak QPS), 5,000 active tickers with heavy skew (top 50 tickers $\approx 60\%$ of ticks), and **2.5M ticks/sec burst** ($\approx 375\text{ MB/sec}$ raw ingress).

* **Performance:** Trade confirmation SLA $< 1\text{ s}$; live tick-to-UI p99 $< 250\text{ ms}$; chart API p99 $< 100\text{ ms}$.

* **Durability:** Zero lost orders or fills once acknowledged ($\text{RPO} = 0$).

* **Consistency:** Strict per-`account_id` ordering for buying power and fills; bounded staleness on charts and downstream analytics.

* **Fault Tolerance & Hot-Key Isolation:** Bursting symbols (e.g., `NVDA`, `AAPL`, `SPY`) must not starve long-tail tickers or overwhelm WebSocket gateways; transient failures recover via exponential backoff with jitter, and poison pills are quarantined to DLQs without stalling partitions.

## 3. Core Entities

* **Account / User** (buying power, account status, pattern-day-trader flags)

* **Instrument** (`symbol`, tick size, trading halt state)

* **MarketTick** (NBBO bid/ask, last trade price, volume, exchange `seq_num`, `exchange_ts_ms`)

* **OHLCVBar** (`symbol`, `timeframe`, `bucket_start_ms`, `open`, `high`, `low`, `close`, `volume`, `is_repaired`)

* **Order** (`order_id`, `account_id`, `symbol`, side, type, qty, status, `client_order_id`)

* **Execution / Fill** (`fill_id`, venue fill price, qty, timestamp)

* **Position & LedgerEntry** (immutable cash/share deltas + balance snapshot)

* **DLQEvent** (`dlq_id`, `event_id`, `topic`, `partition`, `offset`, `error_code`, `attempts`, `status`, `raw_payload_s3_uri`)

## 4. APIs

* `POST /v1/orders` *(Header: `Idempotency-Key`)* $\rightarrow$ `202 Accepted` with `order_id` and `PENDING_RISK` state. Buying power reservation and outbox write happen synchronously before returning `202`.

* `GET /v1/orders/{order_id}` $\rightarrow$ Current order lifecycle, version, and fills.

* `DELETE /v1/orders/{order_id}` $\rightarrow$ Cancel/replace request (serialized against active execution; venue fill wins on race).

* `GET /v1/charts/{symbol}?tf=1d` $\rightarrow$ Cached/pre-aggregated historical OHLCV bars (`ClickHouse` + `CDN`) plus recent/forming bar (`Redis`).

* `WSS /v1/stream/prices` $\rightarrow$ Subscribe/unsubscribe to `symbol` channels; server pushes coalesced 10–30 Hz quote/trade deltas with `seq` and `stale` flags.

* `WSS /v1/stream/orders` $\rightarrow$ Per-user real-time execution/status stream (`ACK`, `PARTIAL_FILL`, `FILLED`, `REJECTED`).

## 5. Diagrams

### v2A: Order & Execution Flow

* **Sync boundary:** `OrderAPI` commits idempotency, transactional outbox rows, and buying-power reservations before returning `202 Accepted`.

* **Async & recovery:** Log-based CDC publishes ordered per-account events to Kafka; transient consumer failures use exponential backoff with jitter before quarantining poison pills to the DLQ.

```mermaid
flowchart LR
  C["Client"] -->|"1. POST /v1/orders"| LB["Edge LB\n(TLS, Auth, Rate Limit)"] -->|"2. Route"| API["Order & Risk API"]

  subgraph Sync["Sync Commit"]
    API <-->|"3. ACID & outbox"| OrdDB[("PostgreSQL (Sharded)\nOrders, Idempotency, Outbox")]
    API <-->|"4. Reserve cash"| LedDB[("PostgreSQL / NewSQL\nLedger & Balances")]
    API <-->|"5. FIX / TCP order & fill"| SOR["Smart Order Router\n/ Venue Adapter"]
  end

  subgraph Bus["Kafka Spine"]
    K_ORD["orders.events\n(key=account_id)"]
    K_FILL["fills.events\n(key=account_id)"]
  end

  OrdDB -.->|"6. Log CDC"| K_ORD
  OrdDB -.->|"7. Log CDC"| K_FILL

  K_ORD -->|"8. Push status"| OrdGW["Order WS GW"] -->|"9. WSS"| C
  K_FILL -->|"10. Project"| Proj["Pos / Fraud / Notify"]
  K_FILL -->|"11. Archive"| Lake[("Amazon S3 + Iceberg")]

  subgraph Recovery["Retry & DLQ"]
    Retry["retry.topic\n(Exp. Backoff + Jitter)"]
    DLQ["dlq.events\n(PostgreSQL Index)"]
  end

  Proj -.->|"12a. Transient err"| Retry -.->|"12b. Re-enqueue"| K_FILL
  Proj -.->|"13. Poison pill"| DLQ
```

### v2B: Market Data Streaming, Charting & Recovery

* **Push vs. Pull:** Live NYSE/Nasdaq feeds use **UDP Multicast (Line A / Line B)** push for lowest latency, with **TCP side-channels** for gap retransmission/snapshots. Kafka consumers (`Coalescer`, `Flink`, `Sink`) are **pull-based**.

* **Hot-Key Strategy:** Top tickers route to sub-sharded `ticks.hot`; raw firehoses are coalesced to 10–30 Hz in Redis before fanning out over WebSockets.

```mermaid
flowchart LR
  subgraph Ingress["1. Exchange Ingress"]
    UDP["NYSE / Nasdaq\n(UDP Multicast A/B)"]
    Norm["Feed Normalizer\n(C++ / Rust / Go)"]
  end

  subgraph Bus["2. Kafka Backbone"]
    T_HOT["ticks.hot\n(sub-sharded)"]
    T_TAIL["ticks.tail\n(symbol)"]
    T_BAR["bars.1m\n(symbol)"]
    T_RETRY["md.retry\n(jitter backoff)"]
    T_DLQ["md.dlq\n(quarantine)"]
  end

  subgraph Compute["3. Stream Compute"]
    Agg["Tick Coalescer\n(10–30Hz Go/Java)"]
    Flink["OHLCV Rollup\n(Apache Flink)"]
    Sink["Batch Sink Worker\n(Kafka Connect / Go)"]
    Replay["Replay Worker\n(Go)"]
  end

  subgraph StorageEdge["4. Storage, DLQ & Edge"]
    Redis[("Redis Cluster\nL1, Pub/Sub, Bar")]
    TSDB[("ClickHouse\nOHLCV Bars")]
    S3[("Amazon S3 + Iceberg\nArchive & Raw DLQ")]
    PG[("PostgreSQL\nDLQ Index")]
    MDGW["WS Gateway\n(Go / Netty)"]
    ChartAPI["Chart API + CDN"]
    Client["Web / Mobile"]
  end

  UDP -->|"1. Raw packets"| Norm
  Norm -->|"2a. Top symbols"| T_HOT
  Norm -->|"2b. Long tail"| T_TAIL

  T_HOT -->|"3. Stream"| Agg
  T_TAIL -->|"3. Stream"| Agg
  Agg -->|"4. 10–30Hz L1"| Redis
  Redis -->|"5. Pub/Sub"| MDGW -->|"6. WSS"| Client

  T_HOT -->|"7. Ticks"| Flink
  T_TAIL -->|"7. Ticks"| Flink
  Flink -->|"8. 1m bars"| T_BAR
  T_BAR -->|"9. Pull & batch"| Sink -->|"10. INSERT"| TSDB
  T_BAR -.->|"11. Forming bar"| Redis
  T_HOT -->|"12. Archive"| S3

  Client -->|"13. GET chart"| ChartAPI
  ChartAPI -.->|"14a. Live/recent"| Redis
  ChartAPI -.->|"14b. History"| TSDB

  Flink -.->|"15. Transient err"| T_RETRY -.->|"16. Re-enqueue"| T_BAR
  Sink -.->|"17. Bad batch"| T_DLQ
  T_DLQ -->|"18a. Index"| PG
  T_DLQ -.->|"18b. Raw payload"| S3
  PG -->|"19. Inspect"| Replay -.->|"20. Replay"| T_BAR
```

## 6. Sample Data (Redis Keys & Payloads)

### Redis Key & Value Design

| Purpose | Redis Key Pattern | Data Type | Value Summary | TTL / Eviction | 
| ----- | ----- | ----- | ----- | ----- | 
| **L1 Latest Quote** | `md:l1:{symbol}` | Hash / JSON | Best bid/ask, last trade, seq, exchange ts | 24h; `allkeys-lru` | 
| **Live Pub/Sub Fan-Out** | `md:pub:{symbol}` (or `#{shard}`) | Pub/Sub channel | Coalesced 10–30 Hz tick/delta frame | Ephemeral | 
| **Forming `1m` Candle** | `md:bar:1m:{symbol}` | Hash / JSON | `open`, `high`, `low`, `close`, `volume`, `bucket_start`, `is_repaired` | $\sim 5\text{m}$ | 
| **Recent Intraday Ring** | `md:bars:1m:{symbol}:recent` | ZSET / List | Last N closed/forming `1m` bars (score = epoch ms) | 2–6h | 
| **Reconnect Gap Cursor** | `md:seq:{symbol}` | String (`uint64`) | Latest published sequence number | 1h | 

### A. Coalesced WebSocket Price Push (`md:pub:AAPL`)

```json
{
  "type": "PRICE_TICK",
  "symbol": "AAPL",
  "seq": 98441201,
  "exchange_ts_ms": 1766068320410,
  "coalesced_count": 14,
  "bid": 248.12,
  "ask": 248.15,
  "last": 248.14,
  "day_volume": 31450900,
  "change_pct": 1.42,
  "stale": false
}
```

### B. Forming `1m` Bar (`md:bar:1m:AAPL`)

```json
{
  "symbol": "AAPL",
  "timeframe": "1m",
  "bucket_start_ms": 1766068320000,
  "open": 248.01,
  "high": 248.30,
  "low": 247.95,
  "close": 248.14,
  "volume": 182400,
  "last_seq": 98441201,
  "is_repaired": false
}
```

### C. Kafka `md.retry` Event (Exponential Backoff + Jitter)

```json
{
  "event_id": "evt_7f91c2a0",
  "source_topic": "ticks.hot",
  "symbol": "NVDA",
  "attempt": 2,
  "max_attempts": 5,
  "next_retry_at_ms": 1766068321840,
  "jitter_ms": 640,
  "error_code": "CLICKHOUSE_TIMEOUT",
  "payload_s3_uri": "s3://rh-md-archive/raw/2026-12-18/NVDA/part-04.parquet"
}
```

### D. PostgreSQL DLQ Index Row (`dlq_events`)

```json
{
  "dlq_id": "dlq_019b4e12",
  "event_id": "evt_7f91c2a0",
  "pipeline": "ch_sink_worker",
  "topic": "ticks.hot",
  "partition": 17,
  "offset": 448192044,
  "symbol": "NVDA",
  "schema_version": "v2",
  "error_code": "NEGATIVE_PRICE_POISON_PILL",
  "attempts": 5,
  "status": "QUARANTINED",
  "raw_payload_s3_uri": "s3://rh-md-dlq/2026-12-18/NVDA/dlq_019b4e12.bin",
  "first_failed_at": "2026-12-18T16:51:55Z"
}
```

## 7. Deep Dive

### 7.1 Storage Recommendations & OHLCV Rollups

| Store Type | Best Fit | Why It Fits | Trade-Off / Watch-Out | 
| ----- | ----- | ----- | ----- | 
| **PostgreSQL (Sharded)** | Orders, Idempotency Keys, Outbox, Ledger, **DLQ Index** | ACID transactions, unique constraints (`Idempotency-Key`, `fill_id`), strong auditability and indexed ops replay. | Shard by `account_id`; avoid storing raw bad exchange tick floods in OLTP Postgres. | 
| **Redis Cluster** | L1 Quotes, Pub/Sub Fan-Out, Forming `1m` Candle, Gap Cursors | Sub-millisecond reads, high concurrency, TTL eviction. | Ephemeral; never the source of truth for balances or permanent history. | 
| **ClickHouse (or TimescaleDB)** | Historical OHLCV Bars (`1m`–`1y`), Execution Slippage, Latency Metrics | High compression on time-ordered data and fast range/rollup aggregations. | Not for live sub-second WS fan-out or random per-account financial mutations. | 
| **Amazon S3 + Iceberg** | Raw Tick Archive, Audit Logs, Bulky Bad-Tick DLQ Payloads | Lowest \$/GB, immutable retention, deterministic replay/backfills. | High read latency; batch/async access only. | 

* **OHLCV Rollup:** `OHLCV` (Open, High, Low, Close, Volume) collapses tick bursts into chart candles—commonly implemented with **Apache Flink** for stateful event-time `1m` tumbling windows and watermarks, while **ClickHouse Materialized Views / TimescaleDB Continuous Aggregates** roll `1m` bars up into `5m`, `1h`, `1d`, and `1w`.

### 7.2 Exchange Ingestion, Deduplication & Out-of-Order Data

* **Push vs. Pull:** Live NYSE/Nasdaq feeds use **UDP Multicast (Line A / Line B)** push; gap recovery and snapshots use **TCP** side-channel pulls. Downstream Kafka consumers are **pull-based**.

* **Deduplication:**

  * *Ingress:* Normalizer maintains an in-memory sliding/ring window keyed by `(feed_source, symbol, msg_type, seq_num)` to drop Line A/B duplicates before Kafka.

  * *Downstream:* Consumers enforce idempotency via unique constraints (`fill_id`, `Idempotency-Key`) and shard leases/fencing epochs so failovers or replays never double-apply state.

* **Out-of-Order Packets:** Order by monotonic exchange `seq_num` (not arrival time). Short per-symbol reorder buffers + Flink watermarks absorb jitter. Stale L1 quotes (`seq_num < latest`) are dropped; late prints arriving after a `1m` bar closes emit a **bar-revision event** (`is_repaired: true`) to `Redis` and `ClickHouse`.

* **Exchange Failures & Halts:** Missing sequence numbers trigger rate-limited TCP retransmission/snapshot pulls. Dead Line A fails over to redundant Line B / backup SIP; trading halts are tracked as first-class state.

### 7.3 Retries with Exponential Backoff, Jitter & DLQ

* **Formula:** $\text{delay} = \text{random}\left(0, \min\left(\text{cap}, \text{base} \times 2^{\text{attempt}}\right)\right)$ (e.g., $\text{base} = 100\text{ ms}$, $\text{cap} = 30\text{ s}$, $\text{max\_attempts} = 5$).

* **Non-blocking retries:** Offload transient failures to a dedicated retry topic (`md.retry` / `retry.topic`) so partitions never stall for healthy symbols or accounts.

* **DLQ quarantine & replay:** After max attempts or poison pills, write indexed metadata to **PostgreSQL** (`dlq_events`), bulky raw payloads to **S3**, commit the Kafka offset, and replay in rate-limited batches after fixing the root cause.