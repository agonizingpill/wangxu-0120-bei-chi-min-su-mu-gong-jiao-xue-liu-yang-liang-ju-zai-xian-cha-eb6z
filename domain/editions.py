"""Publish immutable catalog editions that offline pocket catalogs can synchronize."""
from hashlib import sha256
import json

from domain import fields as parse

# Pocket clients fetch removals first so safety records land before bulk entries.
KIND_ORDER = "CASE kind WHEN 'removal' THEN 0 WHEN 'entry' THEN 1 ELSE 2 END"


def canonical(payload):
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(payload):
    return sha256(canonical(payload).encode()).hexdigest()


def snapshot(conn):
    entries = {}
    tools = conn.execute("SELECT * FROM tools WHERE state='ready' ORDER BY code").fetchall()
    for tool in tools:
        words = {row["term"]: row["weight"] for row in conn.execute(
            "SELECT term,weight FROM tool_words WHERE tool=? ORDER BY term", (tool["code"],),
        )}
        features = [row["feature"] for row in conn.execute(
            "SELECT feature FROM tool_features WHERE tool=? ORDER BY feature", (tool["code"],),
        )]
        entries[tool["code"]] = {
            "tool": tool["code"], "title": tool["title"], "tray": tool["tray"], "kind": tool["kind"],
            "low_mm": tool["low_mm"], "high_mm": tool["high_mm"], "precision_mm": tool["precision_mm"],
            "seal": tool["seal"], "controlled": bool(tool["controlled"]), "revision": tool["revision"],
            "words": words, "features": features,
        }
    cards = {}
    for card in conn.execute(
        "SELECT c.* FROM calibration_cards c JOIN tools t ON t.code=c.tool "
        "WHERE c.status='valid' AND t.state='ready' ORDER BY c.card",
    ):
        cards[card["tool"]] = {
            "card": card["card"], "tool": card["tool"], "seal": card["seal"],
            "measured": card["measured"], "expires": card["expires"],
            "largest_error": card["largest_error"],
        }
    return entries, cards


def diff_removals(conn, previous, entries, cards):
    prev_entries = {rid[len("entry:"):] for rid in previous if rid.startswith("entry:")}
    prev_cards = {rid[len("card:"):] for rid in previous if rid.startswith("card:")}
    removals = {}
    for tool in sorted(prev_entries - set(entries)):
        row = conn.execute("SELECT state FROM tools WHERE code=?", (tool,)).fetchone()
        reason = "tool left ready teaching inventory" if row else "tool left the teaching catalog"
        removals[tool] = {"tool": tool, "kind": "retire", "reason": reason}
    for tool in sorted(prev_entries & set(entries)):
        if tool in prev_cards and tool not in cards:
            removals[tool] = {"tool": tool, "kind": "withdraw",
                              "reason": "signed calibration is no longer valid"}
    return removals


def publish(conn, _body, _role):
    entries, cards = snapshot(conn)
    last = conn.execute("SELECT * FROM sync_editions ORDER BY edition DESC LIMIT 1").fetchone()
    previous = {}
    if last:
        previous = {row["record"]: row["digest"] for row in conn.execute(
            "SELECT record,digest FROM sync_records WHERE edition=?", (last["edition"],),
        )}
    removals = diff_removals(conn, previous, entries, cards)
    records = {f"entry:{tool}": ("entry", payload) for tool, payload in entries.items()}
    records.update({f"card:{tool}": ("card", payload) for tool, payload in cards.items()})
    records.update({f"removal:{tool}": ("removal", payload) for tool, payload in removals.items()})
    previous_base = {rid: d for rid, d in previous.items() if not rid.startswith("removal:")}
    current_base = {rid: digest(payload) for rid, (kind, payload) in records.items() if kind != "removal"}
    if last is not None and not removals and previous_base == current_base:
        return {"edition": last["edition"], "published": False, "entries": last["entries"],
                "cards": last["cards"], "removals": last["removals"]}
    edition = last["edition"] + 1 if last else 1
    conn.execute(
        "INSERT INTO sync_editions(edition,entries,cards,removals) VALUES(?,?,?,?)",
        (edition, len(entries), len(cards), len(removals)),
    )
    for rid in sorted(records):
        kind, payload = records[rid]
        conn.execute(
            "INSERT INTO sync_records VALUES(?,?,?,?,?,?)",
            (edition, rid, kind, payload["tool"], canonical(payload), digest(payload)),
        )
    return {"edition": edition, "published": True, "entries": len(entries),
            "cards": len(cards), "removals": len(removals)}


def status(conn, _body, _role):
    last = conn.execute("SELECT * FROM sync_editions ORDER BY edition DESC LIMIT 1").fetchone()
    if last is None:
        return {"latest": 0, "records": 0}
    count = conn.execute(
        "SELECT count(*) FROM sync_records WHERE edition=?", (last["edition"],),
    ).fetchone()[0]
    return {"latest": last["edition"], "records": count, "entries": last["entries"],
            "cards": last["cards"], "removals": last["removals"], "created_at": last["created_at"]}


def manifest(conn, body, _role):
    edition = parse.number(body["edition"], "catalog edition", 1, 10**9)
    parse.one(conn.execute("SELECT 1 FROM sync_editions WHERE edition=?", (edition,)), "catalog edition")
    rows = conn.execute(
        f"SELECT record,kind,digest FROM sync_records WHERE edition=? ORDER BY {KIND_ORDER},record",
        (edition,),
    ).fetchall()
    return {"edition": edition, "records": rows}


def record(conn, body, _role):
    edition = parse.number(body["edition"], "catalog edition", 1, 10**9)
    name = parse.phrase(body["record"], "edition record", 60)
    row = parse.one(conn.execute(
        "SELECT * FROM sync_records WHERE edition=? AND record=?", (edition, name),
    ), "edition record")
    return {"edition": edition, "record": row["record"], "kind": row["kind"],
            "digest": row["digest"], "payload": json.loads(row["payload"])}


def removals(conn, body, _role):
    since = parse.number(body.get("since", 0), "catalog edition", 0, 10**9)
    rows = conn.execute(
        "SELECT edition,record,payload,digest FROM sync_records WHERE kind='removal' AND edition>? "
        "ORDER BY edition,record", (since,),
    ).fetchall()
    return {"since": since, "removals": [
        {"edition": row["edition"], "record": row["record"], "kind": "removal",
         "digest": row["digest"], "payload": json.loads(row["payload"])} for row in rows
    ]}
