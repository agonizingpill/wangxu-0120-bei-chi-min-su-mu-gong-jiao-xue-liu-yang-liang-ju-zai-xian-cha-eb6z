"""Blend lexical and functional recall before resolving live custody constraints."""
from dataclasses import dataclass
from math import log1p

from runtime.errors import BusinessError
from domain import calibrations, catalog, fields as parse, teaching


@dataclass(frozen=True)
class Need:
    query: str
    words: tuple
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
        return cls(query, words, lower, upper, parse.measure(body["precision_mm"], "target precision", .001, 100),
                   parse.number(body.get("limit", 6), "result limit", 1, 25))


def lexical_hits(conn, words):
    hits = {}
    documents = conn.execute("SELECT count(*) FROM tools WHERE state='ready'").fetchone()[0]
    for word in words:
        matching = conn.execute(
            "SELECT w.tool,w.weight FROM tool_words w JOIN tools t ON t.code=w.tool "
            "WHERE w.term=? AND t.state='ready' ORDER BY w.tool", (word,),
        ).fetchall()
        market = log1p((documents + .5) / (len(matching) + .5))
        for row in matching:
            hits[row["tool"]] = hits.get(row["tool"], 0) + row["weight"] * market
    return {tool: score / len(words) for tool,score in hits.items()}


def coverage_hits(conn, required):
    functions = {}
    for row in conn.execute(
        "SELECT f.tool,f.feature FROM tool_features f JOIN tools t ON t.code=f.tool WHERE t.state='ready'",
    ):
        functions.setdefault(row["tool"], set()).add(row["feature"])
    return {tool: len(required & found) / len(required) for tool,found in functions.items() if required & found}


def occupied(conn, tool):
    return conn.execute("SELECT 1 FROM loans WHERE tool=? AND custody IN ('reserved','collected')", (tool,)).fetchone()


def clearance(conn, item, session, badge, need):
    if item["state"] != "ready":
        return None, "physical sample is unavailable"
    if not teaching.permitted_tool(session,badge,item):
        return None, "protected tool does not qualify for this teaching scope"
    if not item["low_mm"] <= need.lower < need.upper <= item["high_mm"]:
        return None, "requested interval exceeds the physical measuring range"
    if item["precision_mm"] > need.precision:
        return None, "instrument increments exceed classroom precision"
    if not set(teaching.needs(conn,session)) <= set(catalog.features(conn,item["code"])):
        return None, "physical capabilities do not cover the lesson"
    return calibrations.usable(conn,item,session["lesson_day"], need.precision)


def scan(conn, body, _role):
    need = Need.read(body)
    session,badge = teaching.scope(conn, body["lesson"])
    desired = set(teaching.needs(conn,session))
    lexical = lexical_hits(conn,need.words)
    functional = coverage_hits(conn,desired)
    choices, unavailable = [], []
    for key in sorted(lexical.keys() | functional.keys()):
        tool = catalog.entry(conn,key)
        card, reason = clearance(conn,tool,session,badge,need)
        if card is None or occupied(conn,key):
            unavailable.append({"tool": key,"reason": reason or "physical tool already assigned"})
            continue
        lex, features = lexical.get(key,0), functional.get(key,0)
        closeness = (need.upper - need.lower) / (tool["high_mm"] - tool["low_mm"])
        stability = 1 - min(1,card["largest_error"] / need.precision)
        score = round(min(lex,5) * .47 + features * 2.2 + closeness * .42 + stability * .31,7)
        choices.append({"tool": key,"title":tool["title"],"tray":tool["tray"],"score":score,
                        "text_score":round(lex,7),"feature_score":features,"calibration":card["card"],
                        "revision":tool["revision"]})
    choices.sort(key=lambda row: (-row["score"],row["tool"]))
    visible = choices[:need.limit]
    sheet = conn.execute(
        "INSERT INTO search_sheets(lesson,lesson_revision,badge_revision,query,lower_mm,upper_mm,precision_mm)"
        " VALUES(?,?,?,?,?,?,?)",
        (session["code"],session["revision"],badge["revision"],need.query,need.lower,need.upper,need.precision),
    ).lastrowid
    conn.executemany(
        "INSERT INTO sheet_choices VALUES(?,?,?,?,?,?,?,?)",
        [(sheet,row["tool"],row["revision"],row["calibration"],row["score"],row["text_score"],
          row["feature_score"],index) for index,row in enumerate(visible,1)],
    )
    return {"sheet":sheet,"lesson":session["code"],"choices":visible,"unavailable":unavailable[:20]}


def proof(conn, number, item):
    sheet = parse.one(conn.execute("SELECT * FROM search_sheets WHERE id=?", (number,)), "search sheet")
    selection = conn.execute("SELECT * FROM sheet_choices WHERE sheet=? AND tool=?", (number,item)).fetchone()
    if selection is None:
        raise BusinessError("This tool was absent from the signed search sheet")
    session,badge = teaching.scope(conn,sheet["lesson"])
    if (sheet["lesson_revision"],sheet["badge_revision"]) != (session["revision"],badge["revision"]):
        raise BusinessError("Lesson or badge changed; retrieve a new search sheet")
    tool = catalog.entry(conn,item)
    if selection["tool_revision"] != tool["revision"]:
        raise BusinessError("Tool inventory changed; retrieve a new search sheet")
    need = Need(sheet["query"],(),sheet["lower_mm"],sheet["upper_mm"],sheet["precision_mm"],1)
    card, reason = clearance(conn,tool,session,badge,need)
    if card is None:
        raise BusinessError(reason)
    if selection["calibration"] != card["card"]:
        raise BusinessError("Calibration changed; retrieve a new search sheet")
    return session,tool


def sheet_report(conn, body, _role):
    key = parse.number(body["sheet"], "search sheet", 1, 10**9)
    sheet = parse.one(conn.execute("SELECT * FROM search_sheets WHERE id=?", (key,)), "search sheet")
    rows = conn.execute("SELECT * FROM sheet_choices WHERE sheet=? ORDER BY position", (key,)).fetchall()
    result = []
    for selection in rows:
        try:
            proof(conn,key,selection["tool"])
        except BusinessError as error:
            result.append({"tool":selection["tool"],"blocked":str(error)})
        else:
            owned = occupied(conn,selection["tool"])
            result.append({"tool":selection["tool"],"blocked":"retained by another loan" if owned else None})
    return {"sheet":key,"lesson":sheet["lesson"],"recorded":rows,"current":result}
