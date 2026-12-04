CREATE TABLE instructors (
    badge TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    authorized_until TEXT NOT NULL,
    accredited INTEGER NOT NULL CHECK(accredited IN(0,1)),
    enabled INTEGER NOT NULL CHECK(enabled IN(0,1))
);
CREATE TABLE lessons (
    code TEXT PRIMARY KEY,
    badge TEXT NOT NULL REFERENCES instructors(badge),
    topic TEXT NOT NULL,
    lesson_day TEXT NOT NULL,
    room TEXT NOT NULL,
    offsite INTEGER NOT NULL CHECK(offsite IN (0,1)),
    review TEXT NOT NULL CHECK(review IN ('draft','approved','revoked')),
    revision INTEGER NOT NULL DEFAULT 1,
    UNIQUE(badge,lesson_day,room)
);
CREATE TABLE lesson_needs (
    lesson TEXT NOT NULL REFERENCES lessons(code),
    feature TEXT NOT NULL,
    PRIMARY KEY(lesson,feature)
);
