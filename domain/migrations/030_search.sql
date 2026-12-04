CREATE TABLE search_sheets (
    id INTEGER PRIMARY KEY,
    lesson TEXT NOT NULL REFERENCES lessons(code),
    lesson_revision INTEGER NOT NULL,
    badge_revision INTEGER NOT NULL,
    query TEXT NOT NULL,
    lower_mm REAL NOT NULL,
    upper_mm REAL NOT NULL,
    precision_mm REAL NOT NULL
);
CREATE TABLE sheet_choices (
    sheet INTEGER NOT NULL REFERENCES search_sheets(id),
    tool TEXT NOT NULL REFERENCES tools(code),
    tool_revision INTEGER NOT NULL,
    calibration TEXT NOT NULL REFERENCES calibration_cards(card),
    score REAL NOT NULL,
    lexical_score REAL NOT NULL,
    feature_score REAL NOT NULL,
    position INTEGER NOT NULL,
    PRIMARY KEY(sheet,tool),
    UNIQUE(sheet,position)
);
