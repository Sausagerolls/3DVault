from .db import session_scope
from .models import Category, Model, Printer, PrintJob, Setting

DEFAULT_PRINTERS = [
    ("Bambu A1 / P1 / X1", 256, 256, 256),
    ("Bambu A1 mini", 180, 180, 180),
    ("Prusa MK4 / Core One", 250, 210, 220),
    ("Prusa MINI", 180, 180, 180),
]


def seed_defaults() -> None:
    with session_scope() as db:
        if db.query(Printer).filter(Printer.builtin.is_(True)).count() == 0:
            for name, x, y, z in DEFAULT_PRINTERS:
                if not db.query(Printer).filter(Printer.name == name).first():
                    db.add(Printer(name=name, x=x, y=y, z=z, builtin=True))
        # Before 3DVault knew Bambu's cancel codes, prints stopped on the printer were saved as
        # failed with "Printer error 0300400C" or "0500400E". They were cancelled.
        for code in ("0300400C", "0500400E"):
            db.query(PrintJob).filter(
                PrintJob.state == "failed", PrintJob.error == f"Printer error {code}. Check the printer screen."
            ).update({PrintJob.state: "cancelled", PrintJob.error: ""}, synchronize_session=False)
        _move_printed_to_uploads(db)


def _move_printed_to_uploads(db) -> None:
    """Prints sent from a slicer used to be filed in a "Printed" category that 3DVault made.
    They now live in Print Uploads, apart from the library. Move them there once, and remove
    the category if 3DVault's prints were all it held."""
    s = db.get(Setting, "printed_category_id")
    if s is None:
        return
    cat = db.get(Category, int(s.value)) if s.value.isdigit() else None
    if cat is not None:
        from .library import write_sidecar

        for m in db.query(Model).filter(Model.category_id == cat.id):
            m.print_upload, m.category_id, m.untriaged = True, None, False
            db.flush()
            db.refresh(m)
            write_sidecar(m)
        if db.query(Category).filter(Category.parent_id == cat.id).count() == 0:
            db.delete(cat)
    db.delete(s)
