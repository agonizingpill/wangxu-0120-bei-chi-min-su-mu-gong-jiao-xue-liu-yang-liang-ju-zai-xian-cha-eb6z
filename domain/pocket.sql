CREATE TABLE IF NOT EXISTS pocket_state (
    name TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pocket_manifest (
    edition INTEGER NOT NULL,
    record TEXT NOT NULL,
    kind TEXT NOT NULL,
    digest TEXT NOT NULL,
    PRIMARY KEY(edition,record)
);
CREATE TABLE IF NOT EXISTS pocket_staged (
    edition INTEGER NOT NULL,
    record TEXT NOT NULL,
    kind TEXT NOT NULL,
    tool TEXT NOT NULL,
    payload TEXT NOT NULL,
    digest TEXT NOT NULL,
    PRIMARY KEY(edition,record)
);
CREATE TABLE IF NOT EXISTS pocket_entries (
    tool TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    kind TEXT NOT NULL,
    tray TEXT NOT NULL,
    low_mm REAL NOT NULL,
    high_mm REAL NOT NULL,
    precision_mm REAL NOT NULL,
    seal TEXT NOT NULL,
    controlled INTEGER NOT NULL CHECK(controlled IN (0,1)),
    revision INTEGER NOT NULL,
    edition INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS pocket_words (
    tool TEXT NOT NULL REFERENCES pocket_entries(tool),
    term TEXT NOT NULL,
    weight REAL NOT NULL,
    PRIMARY KEY(tool,term)
);
CREATE INDEX IF NOT EXISTS pocket_terms_recall ON pocket_words(term,tool);
CREATE TABLE IF NOT EXISTS pocket_features (
    tool TEXT NOT NULL REFERENCES pocket_entries(tool),
    feature TEXT NOT NULL,
    PRIMARY KEY(tool,feature)
);
CREATE TABLE IF NOT EXISTS pocket_cards (
    card TEXT PRIMARY KEY,
    tool TEXT NOT NULL REFERENCES pocket_entries(tool),
    seal TEXT NOT NULL,
    measured TEXT NOT NULL,
    expires TEXT NOT NULL,
    largest_error REAL NOT NULL,
    edition INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS pocket_removals (
    tool TEXT PRIMARY KEY,
    edition INTEGER NOT NULL,
    kind TEXT NOT NULL,
    reason TEXT NOT NULL
);
