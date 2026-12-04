CREATE TABLE sync_editions (
    edition INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    entries INTEGER NOT NULL,
    cards INTEGER NOT NULL,
    removals INTEGER NOT NULL
);
CREATE TABLE sync_records (
    edition INTEGER NOT NULL REFERENCES sync_editions(edition),
    record TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('entry','card','removal')),
    tool TEXT NOT NULL,
    payload TEXT NOT NULL,
    digest TEXT NOT NULL,
    PRIMARY KEY(edition,record)
);
CREATE INDEX sync_removals_feed ON sync_records(kind,edition) WHERE kind='removal';
