CREATE TABLE calibration_cards (
    card TEXT PRIMARY KEY,
    tool TEXT NOT NULL REFERENCES tools(code),
    seal TEXT NOT NULL,
    measured TEXT NOT NULL,
    expires TEXT NOT NULL,
    largest_error REAL NOT NULL,
    assessor TEXT NOT NULL,
    verifier TEXT,
    digest TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('draft','valid','withdrawn')),
    UNIQUE(tool,digest)
);
CREATE UNIQUE INDEX active_calibration_per_tool ON calibration_cards(tool) WHERE status='valid';
CREATE TABLE calibration_points (
    card TEXT NOT NULL REFERENCES calibration_cards(card),
    expected REAL NOT NULL,
    observed REAL NOT NULL,
    PRIMARY KEY(card,expected)
);
