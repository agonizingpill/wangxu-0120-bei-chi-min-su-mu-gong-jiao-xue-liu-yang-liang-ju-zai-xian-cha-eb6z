CREATE TABLE loans (
    ref TEXT PRIMARY KEY,
    sheet INTEGER NOT NULL REFERENCES search_sheets(id),
    lesson TEXT NOT NULL REFERENCES lessons(code),
    tool TEXT NOT NULL REFERENCES tools(code),
    seal TEXT NOT NULL,
    custody TEXT NOT NULL CHECK(custody IN('reserved','collected','returned','void')),
    checkout_signature TEXT UNIQUE,
    return_signature TEXT UNIQUE,
    received_condition TEXT,
    CHECK(checkout_signature IS NULL OR checkout_signature!=return_signature)
);
CREATE UNIQUE INDEX constrained_physical_custody ON loans(tool) WHERE custody IN ('reserved','collected');
CREATE TABLE handovers (
    id INTEGER PRIMARY KEY,
    ref TEXT NOT NULL REFERENCES loans(ref),
    state TEXT NOT NULL,
    witness TEXT,
    memorandum TEXT NOT NULL
);
