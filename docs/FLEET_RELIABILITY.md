# Fleet reliability on a LAN

Keep one FastAPI hub and its SQLite database. Use expiring heartbeats for node presence, durable uploads for completed reports, and fresh database reads to reconcile the dashboard after a disconnect.

## Node presence

Kubernetes renews a lightweight per-node Lease independently of the richer node status. Consul's TTL checks similarly require an update before a deadline and preserve the remaining validity across an agent restart. Both give a receiver a finite window in which to trust the last report of presence. [Kubernetes node heartbeats](https://kubernetes.io/docs/reference/node/node-status/#heartbeats) · [Consul TTL checks](https://developer.hashicorp.com/consul/docs/register/health-check/vm#ttl-checks)

The hub uses `fleet_nodes.last_seen` to expire Live entries after a configurable window that defaults to five minutes. Benchmarking updates have a separate activity timestamp. The continuous CLI monitor renews presence every 30 seconds, so it cannot keep an abandoned benchmark marked as running. A completed report only affects History. [Fleet setup](../README.md#3-running-fleet-telemetry-lan) · [SQLite store](../backend/sysaware/infrastructure/store.py)

Run `--fleet-monitor` on machines that should stay visible between jobs. An abruptly stopped process stays visible through the heartbeat grace window.

## Benchmark report delivery

The OpenTelemetry Collector buffers failed sends, retries with backoff and jitter, and can persist its queue to survive restart. OTLP explicitly allows duplicates when the client retries after losing an acknowledgement. Prometheus limits Pushgateway to service-level batch outcomes and cautions that pushed series outlive the process that wrote them. The useful pattern here is a retriable delivery of each run's result to SQLite. [Collector resilience](https://opentelemetry.io/docs/collector/resiliency/) · [OTLP acknowledgement behavior](https://opentelemetry.io/docs/specs/otlp/#duplicate-data) · [Prometheus Pushgateway guidance](https://prometheus.io/docs/practices/pushing/)

Each completed CLI invocation generates a report ID and saves the report before attempting delivery. The hub commits the report and its receipt in one transaction. Receipts survive history deletion and pruning, so retrying an acknowledged report cannot restore a deleted row. Clients that omit a report ID still use the original ingest contract. [CLI report sender](../backend/sysaware/cli.py) · [Telemetry ingest](../backend/sysaware/api/services/telemetry.py) · [SQLite store](../backend/sysaware/infrastructure/store.py)

The local queue is scoped to the hub URL and contains report data without API keys. A subsequent benchmark or continuous monitor on the same hub retries delivery in bounded batches with the current API key. Schema rejections are retained on disk for inspection. Recovery requires a writable local disk and either a later CLI invocation or a running monitor. Hub-side deduplication requires the upgraded hub. [Local report queue](../backend/sysaware/infrastructure/fleet_outbox.py)

## Dashboard reconnects

Kubernetes watches changes from a previously read resource version and starts from a fresh list when the retained history no longer covers the client's cursor. Browser `EventSource` can send `Last-Event-ID` when it reconnects. Recovering individual changes still requires a server that stores and replays them. [Kubernetes list and watch](https://kubernetes.io/docs/reference/using-api/api-concepts/#efficient-detection-of-changes) · [HTML EventSource standard](https://html.spec.whatwg.org/multipage/server-sent-events.html#the-last-event-id-header)

SysAware treats stream events as a signal to refresh Live and History from SQLite. It coalesces bursts, runs one refresh at a time, and repeats a refresh if more events arrive during it. Reconnection triggers a fresh read, while polling covers missed events and node expiry. This keeps recovery independent of a replay log. [Event broker](../backend/sysaware/infrastructure/broker.py) · [Live dashboard hook](../frontend/src/hooks/useFleetStream.ts)

## Verification targets

- The hub excludes a stopped CLI after the configured window, and Live reflects the expiry on its next refresh. Delivering a delayed result adds a History row without changing Live presence.
- If the hub commits a report and the acknowledgement is lost, resending the same report ID leaves one row. A different invocation with the same input gets its own row.
- After a network interruption or hub restart, the dashboard converges to the database. A change arriving during a slow refresh appears in the follow-up refresh.
