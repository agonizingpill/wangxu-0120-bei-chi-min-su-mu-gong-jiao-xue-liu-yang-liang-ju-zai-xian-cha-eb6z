"""Offline pocket catalog: versioned synchronization and local sample lookup.

The pocket file is a read-only replica for offsite teaching trips. Editions
activate atomically once every entry and calibration record of that edition
has arrived; retire and withdrawal records apply to the active edition as
soon as they are received. Lending itself stays online and is not possible
from this store.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
from math import log1p
from pathlib import Path
import sqlite3

from runtime import storage
from runtime.errors import BusinessError
from domain import fields as parse
from domain.editions import canonical

SCHEMA = Path(__file__).resolve().parent / "pocket.sql"
BATCH = 25
NOTICE = "offline sample lookup only; lending requires an online search sheet and on-site seal verification"


def connect(path):
    path = Path(path)
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=8)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=8000")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA journal_mode=WAL")
        for sql in storage.statements(SCHEMA):
            conn.execute(sql)
        conn.commit()
    except BaseException:
        conn.close()
        raise
    return conn


@contextmanager
def transaction(path, *, write=True):
    conn = connect(path)
    try:
        conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def state(conn):
    rows = conn.execute("SELECT name,value FROM pocket_state").fetchall()
    values = {row["name"]: row["value"] for row in rows}
    pending = values.get("pending_edition")
    return int(values.get("active_edition", 0)), int(pending) if pending is not None else None


def set_state(conn, name, value):
    if value is None:
        conn.execute("DELETE FROM pocket_state WHERE name=?", (name,))
    else:
        conn.execute(
            "INSERT INTO pocket_state VALUES(?,?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",
            (name, str(value)),
        )


def upsert_removal(conn, edition, payload):
    tool = payload["tool"]
    kept = conn.execute("SELECT edition FROM pocket_removals WHERE tool=?", (tool,)).fetchone()
    if kept is None or kept["edition"] <= edition:
        conn.execute(
            "INSERT INTO pocket_removals VALUES(?,?,?,?) ON CONFLICT(tool) DO UPDATE SET "
            "edition=excluded.edition,kind=excluded.kind,reason=excluded.reason",
            (tool, edition, payload["kind"], payload["reason"]),
        )


def apply_removal(conn, edition, record):
    payload = record["payload"]
    if sha256(canonical(payload).encode()).hexdigest() != record["digest"]:
        raise BusinessError("Removal record failed its digest check", 400)
    active, _pending = state(conn)
    if edition <= active:
        return "stale"
    upsert_removal(conn, edition, payload)
    return "applied"


def ingest(conn, edition, record):
    active, pending = state(conn)
    if edition <= active:
        return "stale"
    expected = conn.execute(
        "SELECT digest FROM pocket_manifest WHERE edition=? AND record=?",
        (edition, record["record"]),
    ).fetchone()
    if expected is None:
        raise BusinessError("Record is not part of the pending catalog edition", 400)
    payload = record["payload"]
    if sha256(canonical(payload).encode()).hexdigest() != expected["digest"]:
        raise BusinessError("Record payload failed its manifest digest", 400)
    if record["kind"] == "removal":
        upsert_removal(conn, edition, payload)
    if edition != pending:
        return "ignored"
    conn.execute(
        "INSERT OR IGNORE INTO pocket_staged VALUES(?,?,?,?,?,?)",
        (edition, record["record"], record["kind"], payload["tool"],
         canonical(payload), expected["digest"]),
    )
    return "staged"


def purge_staging(conn):
    conn.execute("DELETE FROM pocket_staged")
    conn.execute("DELETE FROM pocket_manifest")


def activate(conn, edition):
    staged = conn.execute(
        "SELECT kind,payload FROM pocket_staged WHERE edition=? "
        "ORDER BY CASE kind WHEN 'entry' THEN 0 WHEN 'card' THEN 1 ELSE 2 END,record", (edition,),
    ).fetchall()
    conn.execute("DELETE FROM pocket_cards")
    conn.execute("DELETE FROM pocket_words")
    conn.execute("DELETE FROM pocket_features")
    conn.execute("DELETE FROM pocket_entries")
    for row in staged:
        payload = json.loads(row["payload"])
        if row["kind"] == "entry":
            conn.execute(
                "INSERT INTO pocket_entries VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (payload["tool"], payload["title"], payload["kind"], payload["tray"],
                 payload["low_mm"], payload["high_mm"], payload["precision_mm"], payload["seal"],
                 int(payload["controlled"]), payload["revision"], edition),
            )
            conn.executemany(
                "INSERT INTO pocket_words VALUES(?,?,?)",
                [(payload["tool"], term, weight) for term, weight in sorted(payload["words"].items())],
            )
            conn.executemany(
                "INSERT INTO pocket_features VALUES(?,?)",
                [(payload["tool"], feature) for feature in payload["features"]],
            )
        elif row["kind"] == "card":
            conn.execute(
                "INSERT INTO pocket_cards VALUES(?,?,?,?,?,?,?)",
                (payload["card"], payload["tool"], payload["seal"], payload["measured"],
                 payload["expires"], payload["largest_error"], edition),
            )
    conn.execute("DELETE FROM pocket_removals WHERE edition<=?", (edition,))
    purge_staging(conn)
    set_state(conn, "active_edition", edition)
    set_state(conn, "pending_edition", None)


def report(conn, latest, fetched, activated):
    active, pending = state(conn)
    staged = conn.execute("SELECT count(*) FROM pocket_staged").fetchone()[0]
    total = conn.execute("SELECT count(*) FROM pocket_manifest").fetchone()[0]
    return {"latest": latest, "active_edition": active, "pending_edition": pending,
            "fetched": fetched, "remaining": total - staged, "activated": activated}


def sync(conn, fetch, limit=BATCH):
    active, pending = state(conn)
    latest = fetch("edition-status", {})["latest"]
    if latest <= active:
        if pending is not None:
            set_state(conn, "pending_edition", None)
            purge_staging(conn)
        return report(conn, latest, 0, False)
    for removal in fetch("edition-removals", {"since": active})["removals"]:
        apply_removal(conn, removal["edition"], removal)
    if pending != latest:
        set_state(conn, "pending_edition", latest)
        purge_staging(conn)
        listing = fetch("edition-manifest", {"edition": latest})
        conn.executemany(
            "INSERT INTO pocket_manifest VALUES(?,?,?,?)",
            [(latest, row["record"], row["kind"], row["digest"]) for row in listing["records"]],
        )
        pending = latest
    missing = conn.execute(
        "SELECT m.record FROM pocket_manifest m WHERE m.edition=? AND NOT EXISTS "
        "(SELECT 1 FROM pocket_staged s WHERE s.edition=m.edition AND s.record=m.record) "
        "ORDER BY CASE m.kind WHEN 'removal' THEN 0 WHEN 'entry' THEN 1 ELSE 2 END,m.record",
        (pending,),
    ).fetchall()
    fetched = 0
    for row in missing[:max(1, limit)]:
        record = fetch("edition-record", {"edition": pending, "record": row["record"]})
        ingest(conn, pending, record)
        fetched += 1
    activated = False
    if len(missing) - fetched == 0:
        activate(conn, pending)
        activated = True
    return report(conn, latest, fetched, activated)


def status(conn, _body=None):
    active, pending = state(conn)
    staged = conn.execute("SELECT count(*) FROM pocket_staged").fetchone()[0]
    total = conn.execute("SELECT count(*) FROM pocket_manifest").fetchone()[0]
    return {
        "active_edition": active, "pending_edition": pending, "staged": staged,
        "remaining": total - staged,
        "entries": conn.execute("SELECT count(*) FROM pocket_entries").fetchone()[0],
        "cards": conn.execute("SELECT count(*) FROM pocket_cards").fetchone()[0],
        "removals": conn.execute("SELECT count(*) FROM pocket_removals").fetchone()[0],
    }


@dataclass(frozen=True)
class Need:
    words: tuple
    features: tuple
    day: str
    lower: float
    upper: float
    precision: float
    limit: int

    @classmethod
    def read(cls, body):
        query = parse.phrase(body["query"], "topical query", 180)
        words = parse.terms(query)
        if not 1 <= len(words) <= 20:
            raise BusinessError("Query must carry 1–20 words", 400)
        lower = parse.measure(body["low_mm"], "lower target")
        upper = parse.measure(body["high_mm"], "upper target")
        if upper <= lower:
            raise BusinessError("Requested measurement span is reversed", 400)
        return cls(
            words,
            parse.vocabulary(body["features"], "lesson capability"),
            parse.day(body["day"]),
            lower, upper,
            parse.measure(body["precision_mm"], "target precision", .001, 100),
            parse.number(body.get("limit", 6), "result limit", 1, 25),
        )


def lexical_hits(conn, words):
    hits = {}
    documents = conn.execute(
        "SELECT count(*) FROM pocket_entries WHERE tool NOT IN (SELECT tool FROM pocket_removals)",
    ).fetchone()[0]
    for word in words:
        matching = conn.execute(
            "SELECT tool,weight FROM pocket_words WHERE term=? ORDER BY tool", (word,),
        ).fetchall()
        market = log1p((documents + .5) / (len(matching) + .5))
        for row in matching:
            hits[row["tool"]] = hits.get(row["tool"], 0) + row["weight"] * market
    return {tool: score / len(words) for tool, score in hits.items()}


def coverage_hits(conn, required):
    functions = {}
    for row in conn.execute("SELECT tool,feature FROM pocket_features"):
        functions.setdefault(row["tool"], set()).add(row["feature"])
    return {tool: len(required & found) / len(required) for tool, found in functions.items() if required & found}


def clearance(conn, item, removed, need):
    if item["tool"] in removed:
        return None, removed[item["tool"]]["reason"]
    if item["controlled"]:
        return None, "protected tool does not qualify for this teaching scope"
    if not item["low_mm"] <= need.lower < need.upper <= item["high_mm"]:
        return None, "requested interval exceeds the physical measuring range"
    if item["precision_mm"] > need.precision:
        return None, "instrument increments exceed classroom precision"
    found = {row["feature"] for row in conn.execute(
        "SELECT feature FROM pocket_features WHERE tool=?", (item["tool"],),
    )}
    if not set(need.features) <= found:
        return None, "physical capabilities do not cover the lesson"
    card = conn.execute("SELECT * FROM pocket_cards WHERE tool=?", (item["tool"],)).fetchone()
    if card is None:
        return None, "no current signed calibration"
    if card["seal"] != item["seal"]:
        return None, "signed card belongs to a different seal"
    if not card["measured"] <= need.day <= card["expires"]:
        return None, "outside signed calibration dates"
    if card["largest_error"] > need.precision:
        return None, "calibration error exceeds requested classroom precision"
    return card, None


def search(conn, body):
    need = Need.read(body)
    active, _pending = state(conn)
    removed = {row["tool"]: row for row in conn.execute("SELECT * FROM pocket_removals")}
    lexical = lexical_hits(conn, need.words)
    functional = coverage_hits(conn, set(need.features))
    choices, unavailable = [], []
    for key in sorted(lexical.keys() | functional.keys()):
        item = conn.execute("SELECT * FROM pocket_entries WHERE tool=?", (key,)).fetchone()
        card, reason = clearance(conn, item, removed, need)
        if card is None:
            unavailable.append({"tool": key, "reason": reason})
            continue
        lex, features = lexical.get(key, 0), functional.get(key, 0)
        closeness = (need.upper - need.lower) / (item["high_mm"] - item["low_mm"])
        stability = 1 - min(1, card["largest_error"] / need.precision)
        score = round(min(lex, 5) * .47 + features * 2.2 + closeness * .42 + stability * .31, 7)
        choices.append({"tool": key, "title": item["title"], "tray": item["tray"], "score": score,
                        "text_score": round(lex, 7), "feature_score": features,
                        "calibration": card["card"], "revision": item["revision"]})
    choices.sort(key=lambda row: (-row["score"], row["tool"]))
    return {"active_edition": active, "choices": choices[:need.limit],
            "unavailable": unavailable[:20], "notice": NOTICE}
