from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


model_tags = Table(
    "model_tags",
    Base.metadata,
    Column("model_id", ForeignKey("models.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)

model_printers = Table(
    "model_printers",
    Base.metadata,
    Column("model_id", ForeignKey("models.id", ondelete="CASCADE"), primary_key=True),
    Column("printer_id", ForeignKey("printers.id", ondelete="CASCADE"), primary_key=True),
)

collection_models = Table(
    "collection_models",
    Base.metadata,
    Column("collection_id", ForeignKey("collections.id", ondelete="CASCADE"), primary_key=True),
    Column("model_id", ForeignKey("models.id", ondelete="CASCADE"), primary_key=True),
)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    display_name: Mapped[str] = mapped_column(String(128))
    password_hash: Mapped[str] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(16), default="member")  # admin | member
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Token(Base):
    __tablename__ = "tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    kind: Mapped[str] = mapped_column(String(16))  # session | device
    name: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    user: Mapped[User] = relationship()


class Category(Base):
    __tablename__ = "categories"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", ondelete="CASCADE"), nullable=True
    )
    sort: Mapped[int] = mapped_column(Integer, default=0)
    parent: Mapped["Category | None"] = relationship(remote_side=[id])
    __table_args__ = (UniqueConstraint("parent_id", "name"),)


class Tag(Base):
    __tablename__ = "tags"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)


class Printer(Base):
    __tablename__ = "printers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    x: Mapped[float] = mapped_column(Float)
    y: Mapped[float] = mapped_column(Float)
    z: Mapped[float] = mapped_column(Float)
    builtin: Mapped[bool] = mapped_column(Boolean, default=False)


class Model(Base):
    __tablename__ = "models"
    # Never reuse ids: clients key offline copies by model id.
    __table_args__ = {"sqlite_autoincrement": True}
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(160), unique=True)
    name: Mapped[str] = mapped_column(String(256))
    description: Mapped[str] = mapped_column(Text, default="")
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", ondelete="SET NULL"), nullable=True, index=True
    )
    source_url: Mapped[str] = mapped_column(String(1024), default="")
    author: Mapped[str] = mapped_column(String(256), default="")
    license: Mapped[str] = mapped_column(String(128), default="")
    print_notes: Mapped[str] = mapped_column(Text, default="")
    cover_file_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    untriaged: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    # Sent to a printer's queue from a slicer or the apps. Kept in Print Uploads, apart from the
    # library, until someone adds it to the library.
    print_upload: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    uploader_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    # Aggregates over mesh files, refreshed by the worker.
    size_x: Mapped[float | None] = mapped_column(Float, nullable=True)
    size_y: Mapped[float | None] = mapped_column(Float, nullable=True)
    size_z: Mapped[float | None] = mapped_column(Float, nullable=True)
    tri_count: Mapped[int] = mapped_column(Integer, default=0)
    part_count: Mapped[int] = mapped_column(Integer, default=0)
    # Per-axis max of each part's sorted dimensions (largest first). A model fits a
    # bed when fit_a/b/c <= the bed's sorted dimensions, allowing parts to be rotated.
    fit_a: Mapped[float | None] = mapped_column(Float, nullable=True)
    fit_b: Mapped[float | None] = mapped_column(Float, nullable=True)
    fit_c: Mapped[float | None] = mapped_column(Float, nullable=True)

    category: Mapped[Category | None] = relationship()
    uploader: Mapped[User | None] = relationship()
    tags: Mapped[list[Tag]] = relationship(secondary=model_tags, order_by=Tag.name)
    printers: Mapped[list[Printer]] = relationship(secondary=model_printers)
    files: Mapped[list["File"]] = relationship(
        back_populates="model", cascade="all, delete-orphan", order_by="File.rel_path"
    )
    flags: Mapped[list["Flag"]] = relationship(cascade="all, delete-orphan")


class File(Base):
    __tablename__ = "files"
    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"), index=True)
    rel_path: Mapped[str] = mapped_column(String(1024))
    # mesh | cad | gcode | project | image | photo | doc | other
    kind: Mapped[str] = mapped_column(String(16))
    ext: Mapped[str] = mapped_column(String(16))
    size: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    size_x: Mapped[float | None] = mapped_column(Float, nullable=True)
    size_y: Mapped[float | None] = mapped_column(Float, nullable=True)
    size_z: Mapped[float | None] = mapped_column(Float, nullable=True)
    tri_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    has_thumb: Mapped[bool] = mapped_column(Boolean, default=False)
    has_preview: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending|ready|error
    error: Mapped[str] = mapped_column(Text, default="")
    uploaded_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    model: Mapped[Model] = relationship(back_populates="files")
    # sqlite_autoincrement: never reuse ids, because clients cache thumbnails and previews by file id.
    __table_args__ = (UniqueConstraint("model_id", "rel_path"), {"sqlite_autoincrement": True})


class UserModel(Base):
    """Per-user state for a model: favourite, rating, print status."""

    __tablename__ = "user_models"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    model_id: Mapped[int] = mapped_column(
        ForeignKey("models.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    favourite: Mapped[bool] = mapped_column(Boolean, default=False)
    rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # to_print | printed | failed | needs_remix
    status: Mapped[str | None] = mapped_column(String(16), nullable=True)


class Flag(Base):
    """Shared problem flag on a model."""

    __tablename__ = "flags"
    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(32))  # broken_mesh | missing_parts | bad_scale | other
    note: Mapped[str] = mapped_column(Text, default="")
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Collection(Base):
    __tablename__ = "collections"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16), default="manual")  # manual | smart
    query: Mapped[dict] = mapped_column(JSON, default=dict)
    shared: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    models: Mapped[list[Model]] = relationship(secondary=collection_models)


class Rule(Base):
    """Auto-tag rule applied when models are imported."""

    __tablename__ = "rules"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    field: Mapped[str] = mapped_column(String(16))  # filename | name | source_url | any
    pattern: Mapped[str] = mapped_column(String(256))
    add_tags: Mapped[list] = mapped_column(JSON, default=list)
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", ondelete="SET NULL"), nullable=True
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class Spool(Base):
    """A spool of filament in the spool library. left_g goes down as prints use it."""

    __tablename__ = "spools"
    id: Mapped[int] = mapped_column(primary_key=True)
    brand: Mapped[str] = mapped_column(String(128), default="")
    material: Mapped[str] = mapped_column(String(64), default="PLA")
    # The maker's name for the filament or colour, such as "Basic" or "Galaxy Black".
    name: Mapped[str] = mapped_column(String(128), default="")
    # The owner's own name for the spool, to tell apart spools that are otherwise alike.
    nickname: Mapped[str] = mapped_column(String(64), default="")
    colour: Mapped[str] = mapped_column(String(9), default="")
    diameter: Mapped[float] = mapped_column(Float, default=1.75)
    # Filament on a full spool, and what's left, not counting the spool itself.
    weight_g: Mapped[float] = mapped_column(Float, default=1000)
    left_g: Mapped[float] = mapped_column(Float, default=1000)
    # The empty spool's weight, so a weighed spool can be turned into filament left.
    empty_weight_g: Mapped[float] = mapped_column(Float, default=0)
    price: Mapped[float] = mapped_column(Float, default=0)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    # Set once the spool is used up or put away for good. Kept for its print history.
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class SlotSpool(Base):
    """A spool loaded in one slot of a printer's AMS. The printer's own holder (the external
    spool) is Machine.spool_id."""

    __tablename__ = "slot_spools"
    __table_args__ = (UniqueConstraint("machine_id", "slot"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    machine_id: Mapped[int] = mapped_column(ForeignKey("machines.id", ondelete="CASCADE"), index=True)
    # The AMS tray index as the printer numbers it: unit * 4 + slot.
    slot: Mapped[int] = mapped_column(Integer)
    spool_id: Mapped[int] = mapped_column(ForeignKey("spools.id", ondelete="CASCADE"), index=True)
    loaded_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class SpoolUse(Base):
    """Filament a print took from a spool. A print can take from several when the spool is
    changed partway through."""

    __tablename__ = "spool_uses"
    id: Mapped[int] = mapped_column(primary_key=True)
    spool_id: Mapped[int] = mapped_column(ForeignKey("spools.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("print_jobs.id", ondelete="CASCADE"), index=True)
    grams: Mapped[float] = mapped_column(Float, default=0)
    cost: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class HomeSwitch(Base):
    """A Home Assistant entity (switch, light, fan or input_boolean) attached to a printer."""

    __tablename__ = "home_switches"
    id: Mapped[int] = mapped_column(primary_key=True)
    machine_id: Mapped[int] = mapped_column(ForeignKey("machines.id", ondelete="CASCADE"), index=True)
    entity_id: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(128), default="")
    role: Mapped[str] = mapped_column(String(16), default="other")  # power | light | fan | other
    position: Mapped[int] = mapped_column(Integer, default=0)
    # Turn off this long after a print ends, once the nozzle has cooled and nothing is printing.
    auto_off: Mapped[bool] = mapped_column(Boolean, default=False)
    auto_off_minutes: Mapped[int] = mapped_column(Integer, default=10)
    off_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)  # queued|running|done|error
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class UploadBatch(Base):
    """Staged upload waiting for review before it becomes models."""

    __tablename__ = "upload_batches"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    source: Mapped[str] = mapped_column(String(16), default="web")  # web | inbox | app
    state: Mapped[str] = mapped_column(String(16), default="open")  # open | committed
    # [{"id": "f1", "path": "benchy/hull.stl", "size": 123, "sha256": "...", "dup_model_id": 3}]
    files: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Machine(Base):
    """A real printer 3DVault can send jobs to. Bed-size profiles for the fits filter are `Printer`."""

    __tablename__ = "machines"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    kind: Mapped[str] = mapped_column(String(16))  # bambu | moonraker | prusalink | octoprint | simulated
    host: Mapped[str] = mapped_column(String(256), default="")
    serial: Mapped[str] = mapped_column(String(64), default="")
    # Access code or API key, encrypted with the key in /data (see secretbox.py).
    secret: Mapped[str] = mapped_column(Text, default="")
    printer_id: Mapped[int | None] = mapped_column(ForeignKey("printers.id", ondelete="SET NULL"), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # Set when a print ends; the queue waits until someone confirms the bed is clear.
    needs_clear: Mapped[bool] = mapped_column(Boolean, default=False)
    # Orca printer profile used when slicing for this printer, e.g. "Bambu Lab A1 mini 0.4 nozzle".
    slicer_printer: Mapped[str] = mapped_column(String(256), default="")
    # What's loaded now: the Orca filament profile slices default to, and its colour (#RRGGBB).
    installed_filament: Mapped[str] = mapped_column(String(256), default="")
    installed_colour: Mapped[str] = mapped_column(String(16), default="")
    # A plate cycler swaps the plate between prints (see platecycler.py): the moves that swap it,
    # a wait for the plate to cool first, how many plates the cycler holds, and how many fresh
    # plates are loaded in it now. Swaps stop when none are left.
    plate_cycler: Mapped[bool] = mapped_column(Boolean, default=False)
    cycler_gcode: Mapped[str] = mapped_column(Text, default="")
    cycler_cool_minutes: Mapped[int] = mapped_column(Integer, default=0)
    cycler_plates: Mapped[int] = mapped_column(Integer, default=0)
    cycler_left: Mapped[int] = mapped_column(Integer, default=0)
    # A print finished on the plate, so the cycler swaps it before the next print starts.
    swap_pending: Mapped[bool] = mapped_column(Boolean, default=False)
    # Turn the printer's power switches off once the current print ends, even with prints
    # waiting in the queue, which then wait until it's back on. Cleared once it's off.
    power_off_after: Mapped[bool] = mapped_column(Boolean, default=False)
    # Night mode (see nightmode.py): between night_start and night_end ("HH:MM", in the time
    # zone night_tz) a print runs at the slowest speed, and goes back to its own speed after.
    night_mode: Mapped[bool] = mapped_column(Boolean, default=False)
    night_start: Mapped[str] = mapped_column(String(5), default="22:00")
    night_end: Mapped[str] = mapped_column(String(5), default="07:00")
    night_tz: Mapped[str] = mapped_column(String(64), default="")
    # The job night mode slowed down, and the speed it had before.
    night_job: Mapped[int | None] = mapped_column(Integer, nullable=True)
    night_restore: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # The spool loaded on the printer. Each print 3DVault runs takes its filament off it.
    spool_id: Mapped[int | None] = mapped_column(ForeignKey("spools.id", ondelete="SET NULL"), nullable=True)
    spool_loaded_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    printer: Mapped[Printer | None] = relationship()


class Camera(Base):
    """A network camera watching a printer, shown alongside the printer's own camera."""

    __tablename__ = "cameras"
    id: Mapped[int] = mapped_column(primary_key=True)
    machine_id: Mapped[int] = mapped_column(ForeignKey("machines.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(128))
    # A JPEG snapshot or MJPEG stream (http, https) or an RTSP stream (rtsp, rtsps).
    url: Mapped[str] = mapped_column(Text)
    username: Mapped[str] = mapped_column(String(128), default="")
    # Encrypted like printer access codes (see secretbox.py).
    password: Mapped[str] = mapped_column(Text, default="")
    # Frames a second the server sends on, and the height it scales pictures down to (0 keeps them).
    fps: Mapped[int] = mapped_column(Integer, default=5)
    height: Mapped[int] = mapped_column(Integer, default=0)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PrintJob(Base):
    __tablename__ = "print_jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    machine_id: Mapped[int] = mapped_column(ForeignKey("machines.id", ondelete="CASCADE"), index=True)
    model_id: Mapped[int | None] = mapped_column(ForeignKey("models.id", ondelete="SET NULL"), nullable=True, index=True)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("files.id", ondelete="SET NULL"), nullable=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    # Kept so history still reads well after the model or file is deleted.
    model_name: Mapped[str] = mapped_column(String(256), default="")
    file_name: Mapped[str] = mapped_column(String(1024), default="")
    plate: Mapped[int] = mapped_column(Integer, default=1)
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    # queued | uploading | printing | paused | finished | failed | cancelled
    state: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    progress: Mapped[float] = mapped_column(Float, default=0)
    layer: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_layers: Mapped[int | None] = mapped_column(Integer, nullable=True)
    remaining_s: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error: Mapped[str] = mapped_column(Text, default="")
    # Place in the printer's queue once someone reorders it. Jobs without one wait after those
    # with one, oldest first.
    position: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Filament the print used, the spool it came from and what that cost, kept when it ends.
    filament_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    spool_id: Mapped[int | None] = mapped_column(ForeignKey("spools.id", ondelete="SET NULL"), nullable=True)
    cost: Mapped[float | None] = mapped_column(Float, nullable=True)
    machine: Mapped[Machine] = relationship()
    user: Mapped[User | None] = relationship()


class SliceTask(Base):
    """A request to slice model files for a printer. The worker runs it and adds the result to the model."""

    __tablename__ = "slices"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"), index=True)
    machine_id: Mapped[int | None] = mapped_column(ForeignKey("machines.id", ondelete="SET NULL"), nullable=True)
    file_ids: Mapped[list] = mapped_column(JSON, default=list)
    printer_profile: Mapped[str] = mapped_column(String(256), default="")
    process_profile: Mapped[str] = mapped_column(String(256), default="")
    filament_profiles: Mapped[list] = mapped_column(JSON, default=list)
    overrides: Mapped[dict] = mapped_column(JSON, default=dict)
    state: Mapped[str] = mapped_column(String(16), default="queued")  # queued | slicing | done | failed
    error: Mapped[str] = mapped_column(Text, default="")
    output_file_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)



class SlicerPreset(Base):
    """An OrcaSlicer user preset (printer, process or filament), shared through 3DVault by the
    OrcaSlicer plugin so every OrcaSlicer with the plugin has the same presets. A deleted preset
    is kept as a tombstone, so other OrcaSlicers remove it too."""

    __tablename__ = "slicer_presets"
    __table_args__ = (UniqueConstraint("kind", "name", name="uq_slicer_preset"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))  # machine | process | filament
    name: Mapped[str] = mapped_column(String(256))
    content: Mapped[str] = mapped_column(Text, default="")  # the preset's JSON file
    base_id: Mapped[str] = mapped_column(String(64), default="")  # from the preset's .info file
    hash: Mapped[str] = mapped_column(String(64), default="")
    deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_by: Mapped[str] = mapped_column(String(128), default="")
