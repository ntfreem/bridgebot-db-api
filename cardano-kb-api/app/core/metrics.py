from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

REGISTRY = CollectorRegistry(auto_describe=True)

REQUESTS = Counter("kb_api_requests_total", "HTTP requests", ["method", "route", "status"], registry=REGISTRY)
LATENCY = Histogram(
    "kb_api_request_duration_seconds", "HTTP request latency", ["method", "route"], registry=REGISTRY,
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)
ERRORS = Counter("kb_api_errors_total", "Problem responses by error type", ["type"], registry=REGISTRY)
SEARCHES = Histogram(
    "kb_api_search_duration_seconds", "Search service latency by method", ["method"], registry=REGISTRY,
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5),
)
EMBED_LATENCY = Histogram("kb_api_embedding_duration_seconds", "Query embedding latency", registry=REGISTRY)
DB_UP = Gauge("kb_api_dependency_database_up", "1 when the last database check succeeded", registry=REGISTRY)
EMBEDDER_UP = Gauge("kb_api_dependency_embedder_loaded", "1 when the embedding model is loaded", registry=REGISTRY)
RATE_LIMITED = Counter("kb_api_rate_limited_total", "Requests rejected by the rate limiter", registry=REGISTRY)
