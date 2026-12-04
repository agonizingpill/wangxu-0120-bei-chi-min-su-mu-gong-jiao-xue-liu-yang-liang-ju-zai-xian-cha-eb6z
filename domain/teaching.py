"""Version instructor authorization and classroom requirements."""
from dataclasses import dataclass

from runtime.errors import BusinessError
from domain import fields as parse


@dataclass(frozen=True)
class Request:
    code: str
    badge: str
    topic: str
    room: str
    day: str
    offsite: bool
    features: tuple

    @classmethod
    def read(cls, body):
        return cls(
            parse.code(body["code"], "lesson code"),
            parse.code(body["badge"], "instructor badge"),
            parse.phrase(body["topic"], "topic"),
            parse.code(body["room"], "training room"),
            parse.day(body["day"]),
            parse.flag(body["offsite"], "offsite"),
            parse.vocabulary(body["features"], "lesson capability"),
        )


def instructor(conn, badge):
    return parse.one(conn.execute("SELECT * FROM instructors WHERE badge=?", (badge,)), "instructor badge")


def lesson(conn, code):
    return parse.one(conn.execute("SELECT * FROM lessons WHERE code=?", (code,)), "lesson")


def require_authorized(badge, day):
    if not badge["enabled"] or day > badge["authorized_until"]:
        raise BusinessError("Instructor is outside their authorized dates", 403)


def badge_register(conn, body, _role):
    badge = parse.code(body["badge"], "teacher badge")
    label = parse.phrase(body["label"], "teacher display name")
    until = parse.day(body["authorized_until"])
    accredited = parse.flag(body["accredited"], "custody accreditation")
    conn.execute("INSERT INTO instructors VALUES(?,?,1,?,?,1)", (badge,label,until,accredited))
    return instructor(conn, badge)


def badge_revamp(conn, body, _role):
    badge = instructor(conn, body["badge"])
    revision = parse.number(body["revision"], "badge revision", 1, 10**6)
    if revision != badge["revision"]:
        raise BusinessError("Instructor badge revision already changed")
    enabled = parse.flag(body["enabled"], "badge enabled")
    accredited = parse.flag(body["accredited"], "custody accreditation")
    until = parse.day(body["authorized_until"])
    conn.execute(
        "UPDATE instructors SET enabled=?,accredited=?,authorized_until=?,revision=revision+1 WHERE badge=?",
        (enabled, accredited, until, badge["badge"]),
    )
    return instructor(conn, badge["badge"])


def create(conn, body, _role):
    session = Request.read(body)
    badge = instructor(conn, session.badge)
    require_authorized(badge, session.day)
    conn.execute(
        "INSERT INTO lessons(code,badge,topic,lesson_day,room,offsite,review) VALUES(?,?,?,?,?,?,'draft')",
        (session.code,session.badge,session.topic,session.day,session.room,session.offsite),
    )
    conn.executemany("INSERT INTO lesson_needs VALUES(?,?)", [(session.code,f) for f in session.features])
    return lesson(conn, session.code)


def decide(conn, body, _role):
    session = lesson(conn, body["lesson"])
    revision = parse.number(body["revision"], "lesson revision", 1, 10**6)
    if revision != session["revision"]:
        raise BusinessError("Lesson revision already changed")
    wanted = body["decision"]
    if (session["review"], wanted) not in {("draft","approved"),("approved","revoked"),("draft","revoked")}:
        raise BusinessError("Unpermitted teaching approval transition")
    if wanted == "approved":
        require_authorized(instructor(conn, session["badge"]), session["lesson_day"])
    conn.execute("UPDATE lessons SET review=?,revision=revision+1 WHERE code=?", (wanted, session["code"]))
    return lesson(conn,session["code"])


def needs(conn, session):
    return tuple(row[0] for row in conn.execute(
        "SELECT feature FROM lesson_needs WHERE lesson=? ORDER BY feature", (session["code"],)
    ))


def scope(conn, code):
    session = lesson(conn, code)
    if session["review"] != "approved":
        raise BusinessError("Lesson is outside approved teaching scope", 403)
    badge = instructor(conn,session["badge"])
    require_authorized(badge, session["lesson_day"])
    return session,badge


def permitted_tool(session, badge, tool):
    return not tool["controlled"] or (not session["offsite"] and badge["accredited"])


def brief(conn, body, _role):
    session = lesson(conn, body["lesson"])
    badge = instructor(conn,session["badge"])
    effective = badge["enabled"] and session["lesson_day"] <= badge["authorized_until"]
    return {"lesson": session, "capabilities": needs(conn,session), "badge_revision": badge["revision"],
            "badge_authorized": bool(effective), "controlled_scope": bool(
                effective and session["review"] == "approved" and badge["accredited"] and not session["offsite"]
            )}


def instructor_calendar(conn, body, _role):
    badge = instructor(conn,body["badge"])
    begins = parse.day(body["from"])
    ends = parse.day(body["through"])
    if ends < begins:
        raise BusinessError("Teaching calendar interval is reversed",400)
    rows = conn.execute(
        "SELECT code,topic,lesson_day,room,review FROM lessons WHERE badge=? AND lesson_day BETWEEN ? AND ? "
        "ORDER BY lesson_day,room", (badge["badge"],begins,ends),
    )
    effective = [{"lesson":dict(row),"teachable":bool(
        badge["enabled"] and row["review"] == "approved" and row["lesson_day"] <= badge["authorized_until"]
    )} for row in rows]
    return {"badge":badge["badge"],"revision":badge["revision"],"lessons":effective}
