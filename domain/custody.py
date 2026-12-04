"""Hold and transfer individual sealed specimens with an auditable paper trail."""
from runtime.errors import BusinessError
from domain import catalog, fields as parse, retrieval, teaching


def loan(conn, ref):
    return parse.one(conn.execute("SELECT * FROM loans WHERE ref=?", (ref,)), "custody receipt")


def write_event(conn, ref, state, witness, message):
    conn.execute(
        "INSERT INTO handovers(ref,state,witness,memorandum) VALUES(?,?,?,?)",
        (ref,state,witness,message),
    )


def hold(conn, body, _role):
    ref = parse.code(body["ref"],"custody receipt")
    tool_key = parse.code(body["tool"],"tool")
    sheet = parse.number(body["sheet"],"search sheet",1,10**9)
    session,tool = retrieval.proof(conn,sheet,tool_key)
    if retrieval.occupied(conn,tool_key):
        raise BusinessError("Physical tool already assigned")
    conn.execute(
        "INSERT INTO loans(ref,sheet,lesson,tool,seal,custody) VALUES(?,?,?,?,?,'reserved')",
        (ref,sheet,session["code"],tool_key,tool["seal"]),
    )
    write_event(conn,ref,"reserved",None,"Authorized lesson reservation")
    return loan(conn,ref)


def unique_signature(conn, token):
    if conn.execute("SELECT 1 FROM loans WHERE checkout_signature=? OR return_signature=?", (token,token)).fetchone():
        raise BusinessError("Custody signature already used")


def checkout(conn, body, _role):
    item = loan(conn,body["ref"])
    if item["custody"] != "reserved":
        raise BusinessError("Only reserved tools may be checked out")
    session,tool = retrieval.proof(conn,item["sheet"],item["tool"])
    if parse.day(body["day"]) != session["lesson_day"]:
        raise BusinessError("Checkout must occur on the signed lesson date")
    if body["badge"] != session["badge"]:
        raise BusinessError("Checkout badge does not match signed lesson", 403)
    if body["seal"] != tool["seal"] or item["seal"] != tool["seal"]:
        raise BusinessError("Observed seal disagrees with the custody receipt")
    signed = parse.code(body["signature"],"checkout signature")
    unique_signature(conn,signed)
    conn.execute("UPDATE loans SET custody='collected',checkout_signature=? WHERE ref=?", (signed,item["ref"]))
    write_event(conn,item["ref"],"collected",signed,session["badge"])
    return loan(conn,item["ref"])


def handback(conn, body, _role):
    item = loan(conn,body["ref"])
    if item["custody"] != "collected":
        raise BusinessError("Return requires a physically collected tool")
    tool = catalog.entry(conn,item["tool"])
    seal = parse.code(body["seal"],"observed return seal")
    if seal != item["seal"] or seal != tool["seal"]:
        raise BusinessError("Returned seal is not the one checked out")
    signature = parse.code(body["signature"],"return signature")
    unique_signature(conn,signature)
    condition = body["condition"]
    if condition not in {"sound","needs_inspection"}:
        raise BusinessError("Unrecognized return condition",400)
    reason = parse.phrase(body["note"],"physical return note",140)
    conn.execute(
        "UPDATE loans SET custody='returned',return_signature=?,received_condition=? WHERE ref=?",
        (signature,condition,item["ref"]),
    )
    write_event(conn,item["ref"],"returned",signature,reason)
    if condition == "needs_inspection":
        catalog.quarantine_return(conn,item["tool"],reason)
    return loan(conn,item["ref"])


def release(conn, body, _role):
    item = loan(conn,body["ref"])
    if item["custody"] != "reserved":
        raise BusinessError("Only a provisional custody hold can be voided")
    reason = parse.phrase(body["reason"],"void reason")
    conn.execute("UPDATE loans SET custody='void' WHERE ref=?", (item["ref"],))
    write_event(conn,item["ref"],"void",None,reason)
    return loan(conn,item["ref"])


def reconcile(conn, body, _role):
    session = teaching.lesson(conn, body["lesson"])
    cancelled = []
    for record in conn.execute(
        "SELECT ref,sheet,tool FROM loans WHERE lesson=? AND custody='reserved' ORDER BY ref", (session["code"],),
    ).fetchall():
        try:
            retrieval.proof(conn,record["sheet"],record["tool"])
        except BusinessError as error:
            release(conn,{"ref":record["ref"],"reason":str(error)},"admin")
            cancelled.append(record["ref"])
    return {"lesson":session["code"],"voided":cancelled}


def statement(conn, body, _role):
    item = loan(conn,body["ref"])
    tool = catalog.entry(conn,item["tool"])
    return {"receipt":item,"current_inventory_revision":tool["revision"],
            "physical_state":tool["state"],"trail":conn.execute(
                "SELECT state,witness,memorandum FROM handovers WHERE ref=? ORDER BY id", (item["ref"],),
            ).fetchall()}


def tray_manifest(conn, body, _role):
    tray = parse.code(body["tray"],"tray")
    rows = conn.execute(
        "SELECT t.code,t.state,t.seal,t.revision,l.ref,l.custody,l.lesson "
        "FROM tools t LEFT JOIN loans l ON t.code=l.tool AND l.custody IN ('reserved','collected') "
        "WHERE t.tray=? ORDER BY t.code", (tray,),
    ).fetchall()
    return {"tray":tray,"specimens":[
        {"tool":row["code"],"seal":row["seal"],"inventory_revision":row["revision"],
         "should_be_on_tray":row["custody"] != "collected" and row["state"] == "ready",
         "status":row["custody"] or row["state"],"ref":row["ref"],"lesson":row["lesson"]}
        for row in rows
    ]}
