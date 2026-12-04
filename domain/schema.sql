CREATE TABLE tools (
    code TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    tray TEXT NOT NULL,
    kind TEXT NOT NULL,
    low_mm REAL NOT NULL,
    high_mm REAL NOT NULL CHECK(high_mm>low_mm),
    precision_mm REAL NOT NULL CHECK(precision_mm>0),
    seal TEXT NOT NULL UNIQUE,
    controlled INTEGER NOT NULL CHECK(controlled IN (0,1)),
    state TEXT NOT NULL CHECK(state IN ('ready','inspection','retired')),
    revision INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE tool_words (
    tool TEXT NOT NULL REFERENCES tools(code),
    term TEXT NOT NULL,
    weight REAL NOT NULL,
    PRIMARY KEY(tool,term)
);
CREATE INDEX tool_terms_recall ON tool_words(term,tool);
CREATE TABLE tool_features (
    tool TEXT NOT NULL REFERENCES tools(code),
    feature TEXT NOT NULL,
    PRIMARY KEY(tool,feature)
);
CREATE TABLE catalog_actions (
    id INTEGER PRIMARY KEY,
    tool TEXT NOT NULL REFERENCES tools(code),
    revision INTEGER NOT NULL,
    seal TEXT NOT NULL,
    state TEXT NOT NULL,
    reason TEXT NOT NULL,
    UNIQUE(tool,revision)
);
