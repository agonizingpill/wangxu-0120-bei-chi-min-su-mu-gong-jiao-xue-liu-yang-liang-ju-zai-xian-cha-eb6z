"""Map teaching stores and inventory desk operations to the service roles."""
from domain import calibrations, catalog, custody, editions, retrieval, teaching

ADMIN = ("admin",)
DESK = ("admin","operator")
EVERYONE = ("admin","operator","viewer")

OPERATIONS = {
    "inventory-enter":(catalog.register,ADMIN),
    "inventory-move":(catalog.revise,DESK),
    "inventory-card":(catalog.inventory,EVERYONE),
    "calibration-submit":(calibrations.submit,DESK),
    "calibration-publish":(calibrations.publish,ADMIN),
    "calibration-withdraw":(calibrations.withdraw,ADMIN),
    "calibration-transcript":(calibrations.transcript,DESK),
    "calibration-drift":(calibrations.drift_report,DESK),
    "badge-register":(teaching.badge_register,ADMIN),
    "badge-update":(teaching.badge_revamp,ADMIN),
    "lesson-open":(teaching.create,DESK),
    "lesson-review":(teaching.decide,ADMIN),
    "lesson-brief":(teaching.brief,EVERYONE),
    "instructor-calendar":(teaching.instructor_calendar,DESK),
    "retrieve":(retrieval.scan,EVERYONE),
    "sheet":(retrieval.sheet_report,EVERYONE),
    "reserve":(custody.hold,DESK),
    "checkout":(custody.checkout,DESK),
    "return":(custody.handback,DESK),
    "void":(custody.release,DESK),
    "reconcile":(custody.reconcile,ADMIN),
    "custody-statement":(custody.statement,DESK),
    "tray-manifest":(custody.tray_manifest,DESK),
    "edition-publish":(editions.publish,ADMIN),
    "edition-status":(editions.status,EVERYONE),
    "edition-manifest":(editions.manifest,EVERYONE),
    "edition-record":(editions.record,EVERYONE),
    "edition-removals":(editions.removals,EVERYONE),
}

NO_REPLAY = {"inventory-card","calibration-transcript","lesson-brief","retrieve","sheet","custody-statement",
             "calibration-drift","instructor-calendar","tray-manifest",
             "edition-status","edition-manifest","edition-record","edition-removals"}
