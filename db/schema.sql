/*
Data model: design proposal section 10.
Observed data (filled by the loaders): 
    node, edge_fact, endpoint_reach, endpoint_load, endpoint_call
Run output (filled by tool): 
    decomposition, decomp_parent, cluster, assignment, metric_result, annotation 

SQLite checks foreign keys only when a connection turns them on. 
Every script that opens the database must run: PRAGMA foreign_keys = ON;
*/

PRAGMA foreign_keys = ON; 

-- ------------------------------------------------------------------- observed data
-- One row per node. node_id is a stable fully qualified name. 

CREATE TABLE node (
    node_id         TEXT PRIMARY KEY,
    node_type       TEXT NOT NULL 
                    CHECK (node_type IN ('method', 'class', 'entity', 'endpoint', 'service', 'table', 'queue')),
    name            TEXT NOT NULL,
    fqn             TEXT,
    parent_class    TEXT REFERENCES node (node_id),
    parent_endpoint TEXT REFERENCES node (node_id),
    parent_service  TEXT REFERENCES node (node_id),
    layer           TEXT CHECK (layer IN ('presentation', 'logic', 'persistence')),
    file_path       TEXT,
    loc             INTEGER,
    x               REAL,
    y               REAL,
    team            TEXT
);

-- One row per piece of evidence about a pair of nodes. Raw values only. 
-- Weights are computed when graph is built, never stored.
CREATE TABLE edge_fact (
    edge_id     INTEGER PRIMARY KEY,
    src_node    TEXT NOT NULL REFERENCES node (node_id),
    dst_node    TEXT NOT NULL REFERENCES node (node_id),
    edge_type   TEXT NOT NULL
                CHECK (edge_type IN ('calls', 'uses', 'persists', 'references', 
                                    'extends', 'http', 'publishes', 'subscribes')),
    signal      TEXT NOT NULL CHECK (signal IN ('static', 'dynamic', 'domain')),
    unit_level  TEXT NOT NULL CHECK (unit_level IN ('method', 'class', 'endpoint')),
    measure     TEXT NOT NULL,
    value       REAL NOT NULL,
    provenance  TEXT,
    UNIQUE (src_node, dst_node, edge_type, signal, unit_level, measure)
);

-- Which nodes each endpoint reaches, and in how many hops.
CREATE TABLE endpoint_reach (
    endpoint        TEXT NOT NULL REFERENCES node (node_id),
    node_id         TEXT NOT NULL REFERENCES node (node_id),
    unit_level      TEXT NOT NULL CHECK (unit_level IN ('method', 'class')),
    hops            INTEGER NOT NULL CHECK (hops >= 0),
    background      INTEGER NOT NULL DEFAULT 0 CHECK (background IN (0, 1)),  -- reached only through a queue, after the response (DECISIONS 59)
    volume_share    REAL,
    PRIMARY KEY     (endpoint, node_id)
);

-- Requests per endpoint in one load-test run, from the access logs.
CREATE TABLE endpoint_load (
    run_id          TEXT NOT NULL,
    endpoint        TEXT NOT NULL REFERENCES node (node_id),
    http_method     TEXT NOT NULL,
    num_requests    INTEGER NOT NULL,
    failures        INTEGER NOT NULL DEFAULT 0,
    p50_ms          REAL,
    p95_ms          REAL,
    rps             REAL,
    PRIMARY KEY     (run_id, endpoint, http_method)
);

-- Service-to-service calls (deferred features; table created, left empty)
CREATE TABLE endpoint_call (
    run_id          TEXT NOT NULL,
    caller_endpoint TEXT NOT NULL REFERENCES node (node_id),
    callee_endpoint TEXT NOT NULL REFERENCES node (node_id),
    calls           INTEGER NOT NULL,
    fanout          REAL,
    PRIMARY KEY     (run_id, caller_endpoint, callee_endpoint)
);

-- ------------------------------------------------------------------------- run output 

-- One row per saved decomposition. The seed and weight preset go in params_json.
CREATE TABLE decomposition (
    decomp_id   TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    goal        TEXT,
    algorithm   TEXT NOT NULL,
    params_json TEXT,
    status      TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'saved')),
    notes       TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

-- One row per parent, so C3 can name both C1 and C2. 
CREATE TABLE decomp_parent (
    decomp_id           TEXT NOT NULL REFERENCES decomposition (decomp_id),
    parent_decomp_id    TEXT NOT NULL REFERENCES decomposition (decomp_id),
    PRIMARY KEY (decomp_id, parent_decomp_id)
);

CREATE TABLE cluster (
    decomp_id   TEXT NOT NULL REFERENCES decomposition (decomp_id),
    cluster_id  TEXT NOT NULL,
    label       TEXT,
    color       TEXT,
    PRIMARY KEY (decomp_id, cluster_id)
);

-- Partial is legal: a node with no row is unassigned
CREATE TABLE assignment (
    decomp_id   TEXT NOT NULL,
    node_id     TEXT NOT NULL REFERENCES node (node_id),
    cluster_id  TEXT NOT NULL,
    PRIMARY KEY (decomp_id, node_id),
    FOREIGN KEY (decomp_id, cluster_id) REFERENCES cluster (decomp_id, cluster_id)
);

-- cluster_id is empty for a metric of the whole decomposition
CREATE TABLE metric_result (
    decomp_id   TEXT NOT NULL REFERENCES decomposition (decomp_id),
    metric      TEXT NOT NULL,
    scope       TEXT NOT NULL,
    cluster_id  TEXT,
    value       REAL
);

-- Labels and flags - source keeps LLM output out of partitions and metrics 
CREATE TABLE annotation (
    annotation_id   INTEGER PRIMARY KEY,
    target_type     TEXT NOT NULL CHECK (target_type IN ('node', 'cluster', 'decomp')),
    target_id       TEXT NOT NULL,
    kind            TEXT NOT NULL,
    label           TEXT,
    rationale       TEXT,
    score           REAL,
    source          TEXT NOT NULL CHECK (source IN ('computed', 'llm', 'human')),
    model           TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    accepted        INTEGER CHECK (accepted IN (0, 1))
);


