"""Inventory physical tools and their recall vocabulary in one transaction."""
from dataclasses import dataclass

from runtime.errors import BusinessError
from domain import fields as parse


@dataclass(frozen=True)
class InventoryCard:
    code: str
    title: str
    tray: str
    kind: str
    low: float
    high: float
    precision: float
    seal: str
    controlled: bool
    features: tuple
    synonyms: tuple

    @classmethod
    def read(cls, body):
        lower = parse.measure(body["low_mm"], "lower measure")
        upper = parse.measure(body["high_mm"], "upper measure")
        precision = parse.measure(body["precision_mm"], "precision", 0.001, 100)
        if upper - lower < precision * 4:
            raise BusinessError("Inventory span is too narrow for its precision")
        kind = parse.phrase(body["kind"], "tool family", 35).casefold()
        return cls(
            parse.code(body["code"], "inventory number"),
            parse.phrase(body["title"], "title"),
            parse.code(body["tray"], "tray"),
            kind, lower, upper, precision,
            parse.code(body["seal"], "seal"),
            parse.flag(body["controlled"], "controlled sample"),
            parse.vocabulary(body["features"], "feature"),
            parse.vocabulary(body["synonyms"], "synonym"),
        )


def entry(conn, tool):
    return parse.one(conn.execute("SELECT * FROM tools WHERE code=?", (tool,)), "inventory tool")


def features(conn, tool):
    return tuple(row[0] for row in conn.execute(
        "SELECT feature FROM tool_features WHERE tool=? ORDER BY feature", (tool,)
    ))


def event(conn, row, reason):
    conn.execute(
        "INSERT INTO catalog_actions(tool,revision,seal,state,reason) VALUES(?,?,?,?,?)",
        (row["code"], row["revision"], row["seal"], row["state"], reason),
    )


def store_vocabulary(conn, tool, title, kind, aliases):
    words = {term: 1.25 for term in aliases}
    words.update({term: 1.75 for term in parse.terms(kind)})
    words.update({term: 2.5 for term in parse.terms(title)})
    conn.execute("DELETE FROM tool_words WHERE tool=?", (tool,))
    conn.executemany("INSERT INTO tool_words VALUES(?,?,?)",
                     [(tool, term, weight) for term, weight in sorted(words.items())])


def register(conn, body, _role):
    card = InventoryCard.read(body)
    if conn.execute("SELECT 1 FROM catalog_actions WHERE seal=?", (card.seal,)).fetchone():
        raise BusinessError("A retired or registered physical seal cannot be reused")
    conn.execute(
        "INSERT INTO tools(code,title,tray,kind,low_mm,high_mm,precision_mm,seal,controlled,state)"
        " VALUES(?,?,?,?,?,?,?,?,?,'ready')",
        (card.code, card.title, card.tray, card.kind, card.low, card.high, card.precision,
         card.seal, card.controlled),
    )
    store_vocabulary(conn, card.code, card.title, card.kind, card.synonyms)
    conn.executemany("INSERT INTO tool_features VALUES(?,?)", [(card.code, item) for item in card.features])
    saved = entry(conn, card.code)
    event(conn, saved, "entered teaching inventory")
    return inventory(conn, {"tool": saved["code"]}, _role)


def inventory(conn, body, _role):
    tool = entry(conn, parse.code(body["tool"], "inventory number"))
    return {"inventory": tool, "features": features(conn, tool["code"]),
            "changes": conn.execute(
                "SELECT revision,seal,state,reason FROM catalog_actions WHERE tool=? ORDER BY revision", (tool["code"],),
            ).fetchall()}


def revise(conn, body, _role):
    tool = entry(conn, body["tool"])
    revision = parse.number(body["revision"], "inventory revision", 1, 10**6)
    if revision != tool["revision"]:
        raise BusinessError("Inventory revision has changed")
    if tool["state"] == "retired":
        raise BusinessError("Retired tools cannot be revised")
    if conn.execute("SELECT 1 FROM loans WHERE tool=? AND custody='collected'", (tool["code"],)).fetchone():
        raise BusinessError("Collected tools require a completed return")
    state = body["state"]
    if state not in {"ready", "inspection", "retired"} or state == tool["state"]:
        raise BusinessError("Invalid inventory state transition")
    seal = parse.code(body.get("seal", tool["seal"]), "replacement seal")
    if seal != tool["seal"] and (tool["state"], state) != ("inspection", "ready"):
        raise BusinessError("A seal can change only at physical inspection clearance")
    if (tool["state"], state) == ("inspection", "ready") and seal == tool["seal"]:
        raise BusinessError("Inspection clearance requires a fresh seal")
    if seal != tool["seal"] and conn.execute("SELECT 1 FROM catalog_actions WHERE seal=?", (seal,)).fetchone():
        raise BusinessError("A retired physical seal cannot be reused")
    reason = parse.phrase(body["reason"], "inventory change reason")
    conn.execute("UPDATE tools SET revision=revision+1,state=?,seal=? WHERE code=?",
                 (state, seal, tool["code"]))
    saved = entry(conn, tool["code"])
    event(conn, saved, reason)
    return saved


def quarantine_return(conn, tool, reason):
    row = entry(conn, tool)
    if row["state"] == "ready":
        conn.execute("UPDATE tools SET revision=revision+1,state='inspection' WHERE code=?", (tool,))
        event(conn, entry(conn, tool), reason)
