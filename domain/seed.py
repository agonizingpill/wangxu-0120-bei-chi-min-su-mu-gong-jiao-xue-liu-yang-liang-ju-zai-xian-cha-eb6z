"""Seed the training shelf and produce a harmless isolated custody demonstration."""
import json
from pathlib import Path

from domain import calibrations, catalog, custody, retrieval, teaching
from runtime.errors import BusinessError

DIRECTORY = Path(__file__).resolve().parents[1] / "fixtures"


def read(file):
    return json.loads((DIRECTORY / (file + ".json")).read_text(encoding="utf-8"))


def seed(conn):
    pieces = read("catalog")
    cards = read("calibration")
    labs = read("labs")
    for tool in pieces:
        if not conn.execute("SELECT 1 FROM tools WHERE code=?", (tool["code"],)).fetchone():
            catalog.register(conn,tool,"admin")
    for paper in cards:
        if not conn.execute("SELECT 1 FROM calibration_cards WHERE card=?", (paper["card"],)).fetchone():
            draft = calibrations.submit(conn,paper,"operator")
            calibrations.publish(conn,{"card":draft["card"],"digest":draft["digest"],"verifier":"Control desk"},"admin")
    for badge in labs["badges"]:
        if not conn.execute("SELECT 1 FROM instructors WHERE badge=?", (badge["badge"],)).fetchone():
            teaching.badge_register(conn,badge,"admin")
    for lesson in labs["lessons"]:
        if not conn.execute("SELECT 1 FROM lessons WHERE code=?", (lesson["code"],)).fetchone():
            draft = teaching.create(conn,lesson,"operator")
            teaching.decide(conn,{"lesson":draft["code"],"revision":1,"decision":"approved"},"admin")
    return {"catalog":len(pieces),"calibrations":len(cards),"lessons":len(labs["lessons"])}


def demo(conn):
    request = {"lesson":"LESSON-TRAVEL","query":"rabbet gauge","low_mm":10,"high_mm":62,"precision_mm":.2}
    shortlist = retrieval.scan(conn,request,"viewer")
    choice = shortlist["choices"][0]
    ref = {"ref":"LOAN-DEMO","sheet":shortlist["sheet"],"tool":choice["tool"]}
    held = custody.hold(conn,ref,"operator")
    transfer = {"ref":held["ref"],"seal":held["seal"],"day":"2026-12-20",
                "badge":"BADGE-MEI","signature":"CHECK-OUT"}
    try:
        custody.checkout(conn,dict(transfer,seal="SEAL-WRONG"),"operator")
    except BusinessError as error:
        refusal = error.payload()
    else:
        raise RuntimeError("Incorrect physical seal was accepted")
    custody.checkout(conn,transfer,"operator")
    available = retrieval.scan(conn,request,"viewer")
    custody.handback(conn,{"ref":held["ref"],"seal":held["seal"],"signature":"CHECK-IN",
                          "condition":"needs_inspection","note":"Marked slide in practice"},"operator")
    return {"shortlist":shortlist,"wrong_seal":refusal,"during_loan":available,
            "receipt":custody.statement(conn,{"ref":held["ref"]},"operator")}
