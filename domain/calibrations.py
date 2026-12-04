"""Review multi-point calibration cards and enforce their physical seal scope."""
from datetime import date
from hashlib import sha256
import json

from runtime.errors import BusinessError
from domain import catalog, fields as parse

MAX_VALID_DAYS = 180


def card(conn, code):
    return parse.one(conn.execute("SELECT * FROM calibration_cards WHERE card=?", (code,)), "calibration card")


def points(body, tool):
    readings = body["points"]
    if not isinstance(readings, list) or not 3 <= len(readings) <= 8:
        raise BusinessError("Three to eight calibration readings are required", 400)
    result = {}
    for item in readings:
        if not isinstance(item, dict):
            raise BusinessError("Readings must be objects", 400)
        expected = parse.measure(item["expected"], "reference", tool["low_mm"], tool["high_mm"])
        observed = parse.measure(item["observed"], "indicated measure")
        if expected in result:
            raise BusinessError("A calibration reference was repeated")
        result[expected] = observed
    values = sorted(result.items())
    low, high = tool["low_mm"], tool["high_mm"]
    allowance = (high - low) * .15
    if values[0][0] > low + allowance or values[-1][0] < high - allowance:
        raise BusinessError("Calibration must sample both ends of the teaching range")
    return values


def submit(conn, body, _role):
    name = parse.code(body["card"], "calibration card")
    tool = catalog.entry(conn, body["tool"])
    seal = parse.code(body["seal"], "calibration seal")
    if tool["state"] != "ready" or seal != tool["seal"]:
        raise BusinessError("Calibration requires a ready tool bearing its current seal")
    measured = parse.day(body["measured"])
    expires = parse.day(body["expires"])
    age = (date.fromisoformat(expires) - date.fromisoformat(measured)).days
    if not 1 <= age <= MAX_VALID_DAYS:
        raise BusinessError("Invalid calibration validity interval")
    assessor = parse.phrase(body["assessor"], "assessor", 45)
    readings = points(body, tool)
    error = round(max(abs(observed - expected) for expected, observed in readings), 7)
    digest = sha256(json.dumps((tool["code"], seal, measured, expires, readings)).encode()).hexdigest()
    conn.execute(
        "INSERT INTO calibration_cards(card,tool,seal,measured,expires,largest_error,assessor,digest,status)"
        " VALUES(?,?,?,?,?,?,?,?,'draft')",
        (name, tool["code"], seal, measured, expires, error, assessor, digest),
    )
    conn.executemany("INSERT INTO calibration_points VALUES(?,?,?)",
                     [(name, expected, observed) for expected, observed in readings])
    return card(conn, name)


def publish(conn, body, _role):
    value = card(conn, body["card"])
    tool = catalog.entry(conn, value["tool"])
    verifier = parse.phrase(body["verifier"], "verifier", 45)
    if value["status"] != "draft" or value["digest"] != body["digest"]:
        raise BusinessError("Calibration draft or digest changed")
    if verifier.casefold() == value["assessor"].casefold():
        raise BusinessError("Calibration needs an independent witness")
    if value["seal"] != tool["seal"] or tool["state"] != "ready":
        raise BusinessError("Physical seal changed before calibration approval")
    if value["largest_error"] > tool["precision_mm"]:
        raise BusinessError("Calibration is outside declared measurement precision")
    previous = conn.execute(
        "SELECT * FROM calibration_cards WHERE tool=? AND status='valid'", (value["tool"],)
    ).fetchone()
    if previous and value["measured"] <= previous["measured"]:
        raise BusinessError("A superseding calibration must be measured later")
    if previous:
        conn.execute("UPDATE calibration_cards SET status='withdrawn' WHERE card=?", (previous["card"],))
    conn.execute("UPDATE calibration_cards SET status='valid',verifier=? WHERE card=?", (verifier,value["card"]))
    return card(conn, value["card"])


def withdraw(conn, body, _role):
    value = card(conn, body["card"])
    if value["status"] != "valid":
        raise BusinessError("Calibration is no longer active")
    conn.execute("UPDATE calibration_cards SET status='withdrawn' WHERE card=?", (value["card"],))
    return card(conn, value["card"])


def usable(conn, tool, date, precision):
    value = conn.execute(
        "SELECT * FROM calibration_cards WHERE tool=? AND status='valid'", (tool["code"],)
    ).fetchone()
    if value is None:
        return None, "no current signed calibration"
    if value["seal"] != tool["seal"]:
        return None, "signed card belongs to a different seal"
    if not value["measured"] <= date <= value["expires"]:
        return None, "outside signed calibration dates"
    if value["largest_error"] > precision:
        return None, "calibration error exceeds requested classroom precision"
    return value, None


def transcript(conn, body, _role):
    value = card(conn, body["card"])
    readings = conn.execute(
        "SELECT expected,observed FROM calibration_points WHERE card=? ORDER BY expected", (value["card"],)
    ).fetchall()
    return {"card": value, "point_count": len(readings), "points": [
        {"expected": row["expected"], "observed": row["observed"],
         "signed_offset": round(row["observed"] - row["expected"], 7)} for row in readings
    ]}


def drift_report(conn, body, _role):
    current = card(conn,body["card"])
    prior = card(conn,body["prior"])
    if current["tool"] != prior["tool"] or current["seal"] != prior["seal"]:
        raise BusinessError("Drift comparison requires matching tool and seal")
    rows = conn.execute(
        "SELECT first.expected,last.observed-first.observed AS drift "
        "FROM calibration_points first JOIN calibration_points last ON first.expected=last.expected "
        "WHERE first.card=? AND last.card=? ORDER BY first.expected", (prior["card"],current["card"]),
    ).fetchall()
    return {"card":current["card"],"prior":prior["card"],"common_points":len(rows),
            "point_drift":[{"expected":row["expected"],"drift":round(row["drift"],7)} for row in rows]}
