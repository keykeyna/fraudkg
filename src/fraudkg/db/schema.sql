PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS accounts (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('admin','user')),
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS products (
    id TEXT PRIMARY KEY, name TEXT, category TEXT, city TEXT,
    photo TEXT                      -- URL de la photo (ex. /img/products/P1.jpg ou image du propriétaire)
);

CREATE TABLE IF NOT EXISTS reviewers (
    id           TEXT PRIMARY KEY,
    name         TEXT,
    n_reviews    INTEGER NOT NULL DEFAULT 0,
    is_fraudster INTEGER            -- NULL si inconnu
);

CREATE TABLE IF NOT EXISTS reviews (
    id             TEXT PRIMARY KEY,
    node_idx       INTEGER,         -- indice du nœud dans le graphe de calcul (GNN)
    source         TEXT NOT NULL CHECK (source IN ('yelpchi','synthetic','demo','submitted')),
    reviewer_id    TEXT REFERENCES reviewers(id),
    author_account INTEGER REFERENCES accounts(id),
    product_id     TEXT REFERENCES products(id),
    stars          INTEGER CHECK (stars IS NULL OR stars BETWEEN 1 AND 5),
    text           TEXT,
    label          INTEGER,         -- vérité terrain (0/1) si connue
    rules_score    REAL,
    gnn_score      REAL,
    baseline_score REAL,
    score          REAL,            -- score final affiché
    auto_status    TEXT,            -- confirmed|suspect|ok
    status         TEXT NOT NULL DEFAULT 'ok'
                   CHECK (status IN ('confirmed','suspect','review','pending','ok')),
    admin_status   TEXT,            -- statut forcé par l'administrateur
    split          TEXT CHECK (split IS NULL OR split IN ('train','val','test')),
                                    -- partition du dataset : un score 'train' est mesuré
                                    -- sur des données vues à l'entraînement (non évaluatif)
    motifs         TEXT NOT NULL DEFAULT '[]',   -- JSON : codes de motifs
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS ix_reviews_status   ON reviews(status);
CREATE INDEX IF NOT EXISTS ix_reviews_score    ON reviews(score DESC);
CREATE INDEX IF NOT EXISTS ix_reviews_reviewer ON reviews(reviewer_id);
CREATE INDEX IF NOT EXISTS ix_reviews_product  ON reviews(product_id);
CREATE INDEX IF NOT EXISTS ix_reviews_node     ON reviews(node_idx);

CREATE TABLE IF NOT EXISTS explanations (
    review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    model     TEXT NOT NULL,
    payload   TEXT NOT NULL,        -- JSON
    PRIMARY KEY (review_id, model)
);

CREATE TABLE IF NOT EXISTS dataset_meta (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL,
    version      TEXT,
    source_url   TEXT,
    license      TEXT,
    sha256       TEXT,
    n_nodes      INTEGER,
    n_edges      INTEGER,
    n_spam       INTEGER,
    is_synthetic INTEGER NOT NULL DEFAULT 0,
    limits       TEXT,
    loaded_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS model_runs (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    kind       TEXT NOT NULL CHECK (kind IN ('baseline','gnn')),
    trained_at TEXT NOT NULL DEFAULT (datetime('now')),
    dataset_id INTEGER REFERENCES dataset_meta(id),
    params     TEXT,                -- JSON (hyperparamètres, graine, split)
    metrics    TEXT NOT NULL,       -- JSON (test + validation)
    confusion  TEXT,                -- JSON
    history    TEXT                 -- JSON (courbe de loss)
);

CREATE TABLE IF NOT EXISTS audit_log (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    ts      TEXT NOT NULL DEFAULT (datetime('now')),
    actor   TEXT,
    action  TEXT NOT NULL,
    target  TEXT,
    details TEXT
);

-- Journal des tentatives de connexion (limitation de débit / verrouillage temporaire)
CREATE TABLE IF NOT EXISTS login_attempts (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    ts       TEXT NOT NULL DEFAULT (datetime('now')),
    username TEXT NOT NULL COLLATE NOCASE,
    ip       TEXT NOT NULL DEFAULT '',
    success  INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_login_user_ip ON login_attempts(username, ip, ts);
CREATE INDEX IF NOT EXISTS ix_login_ip      ON login_attempts(ip, ts);
