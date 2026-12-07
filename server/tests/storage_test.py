"""Storage page test: moves the library to a fake drive, unplugs it, renames it, moves back.

Start a throwaway server with VAULT_MEDIA_ROOT=<dir>/media VAULT_MEDIA_FAKE_MOUNTS=1 on port 8011,
library/inbox/data under <dir>, a USBDRIVE folder in media, seed it (writes <dir>/login.json),
then run: python storage_test.py <dir>. Synthetic data only."""
import json, pathlib, shutil, sys, time
import httpx

SP = pathlib.Path(sys.argv[1])
media = SP / "media"
login = json.loads((SP / "login.json").read_text())
c = httpx.Client(base_url="http://localhost:8011/api/v1", timeout=60)
c.headers["Authorization"] = "Bearer " + c.post("/auth/login", json={**login, "device_name": "storage-test"}).json()["token"]


def ok(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        sys.exit(1)


def make_model(name):
    """Upload a tiny STL as a new model. Returns (status of the commit, slug or None)."""
    b = c.post("/uploads").json()["id"]
    stl = b"solid s\n facet normal 0 0 0\n  outer loop\n   vertex 0 0 0\n   vertex 1 0 0\n   vertex 0 1 0\n  endloop\n endfacet\nendsolid s\n"
    up = c.post(f"/uploads/{b}/files", files=[("files", (name.replace(" ", "_") + ".stl", stl, "model/stl"))], data={"paths": [""]})
    up.raise_for_status()
    fid = up.json()["files"][0]["id"]
    r = c.post(f"/uploads/{b}/commit", json={"groups": [{"name": name, "file_ids": [fid], "category_id": None, "tags": [], "source_url": "", "skip_duplicates": False}]})
    if r.status_code != 200:
        return r.status_code, None
    return 200, c.get(f"/models/{r.json()['model_ids'][0]}").json()["slug"]


def wait_move():
    for _ in range(120):
        s = c.get("/storage").json()
        if s["move"] and s["move"]["phase"] in ("done", "failed"):
            return s
        time.sleep(0.5)
    raise SystemExit("move timed out")


models = c.get("/models", params={"page_size": 100}).json()["items"]
mid = models[0]["id"]
detail = c.get(f"/models/{mid}").json()
fid = detail["files"][0]["id"]
original = c.get(f"/files/{fid}/download").content

s = c.get("/storage").json()
ok(s["available"] and not s["on_drive"] and s["online"], "starts on internal storage")
drives = c.get("/storage/drives").json()
ok([d["label"] for d in drives] == ["USBDRIVE"], f"lists the drive: {drives}")

# A folder on the drive with someone else's files in it is refused.
other = media / "USBDRIVE" / "3dvault" / "library"
other.mkdir(parents=True)
(other / "holiday.jpg").write_bytes(b"not ours")
r = c.post("/storage/move", json={"target": str(media / "USBDRIVE")})
ok(r.status_code == 409 and "didn't put there" in r.json()["detail"], "refuses a folder with other files")
shutil.rmtree(media / "USBDRIVE" / "3dvault")

r = c.post("/storage/move", json={"target": str(media / "USBDRIVE")})
ok(r.status_code == 202, f"move starts: {r.text}")
s = wait_move()
ok(s["move"]["phase"] == "done", f"move finishes: {s['move']}")
ok(s["on_drive"] and s["label"] == "USBDRIVE" and s["library_folder"].endswith("USBDRIVE/3dvault/library"), "now on the drive")
ok((media / "USBDRIVE" / ".3dvault-drive").exists(), "drive marker written")
src_files = sorted(p.relative_to(SP / "library").as_posix() for p in (SP / "library").rglob("*") if p.is_file())
dst_files = sorted(p.relative_to(media / "USBDRIVE/3dvault/library").as_posix() for p in (media / "USBDRIVE/3dvault/library").rglob("*") if p.is_file() and p.name != ".3dvault-copy")
ok(src_files == dst_files and len(src_files) > 9, f"all {len(src_files)} files copied")
ok(c.get(f"/files/{fid}/download").content == original, "download reads from the drive, same bytes")
ok(s["old_copy_bytes"] > 0, "old copy reported")

# New model lands on the drive.
code, new_slug = make_model("After move")
ok(code == 200 and (media / "USBDRIVE/3dvault/library" / new_slug).is_dir(), "new model folder made on the drive")
ok(not (SP / "library" / new_slug).exists(), "not on internal storage")

# Unplug: the mount point disappears.
shutil.move(str(media / "USBDRIVE"), str(SP / "unplugged"))
time.sleep(3.5)
s = c.get("/storage").json()
ok(not s["online"] and "isn't connected" not in json.dumps(s), "reports offline")
r = c.get(f"/files/{fid}/download")
ok(r.status_code == 503 and "isn't connected" in r.json()["detail"], f"download says drive unplugged: {r.status_code}")
code, _ = make_model("While unplugged")
ok(code == 503, f"new model refused: {code}")
r = c.get("/models", params={"page_size": 100})
ok(r.status_code == 200 and r.json()["total"] == 10, "browsing still works")
errors_before = c.get("/jobs/summary").json()["counts"].get("error", 0)
c.post("/admin/rescan")
time.sleep(8)
summary = c.get("/jobs/summary").json()["counts"]
ok(summary.get("error", 0) == errors_before and summary.get("queued", 0) >= 1, f"rescan waits instead of failing: {summary}")
ok(not (media / "USBDRIVE").exists(), "nothing made where the drive was")
ok(c.get(f"/models/{mid}").json()["files"], "files not marked missing")

# Same folder name left empty (as a stale mount point) still counts as unplugged.
(media / "USBDRIVE").mkdir()
time.sleep(3.5)
ok(not c.get("/storage").json()["online"], "empty mount point isn't taken for the drive")
(media / "USBDRIVE").rmdir()

# Plug back in under a new name.
shutil.move(str(SP / "unplugged"), str(media / "RENAMED"))
time.sleep(3.5)
s = c.get("/storage").json()
ok(s["online"] and s["library_folder"].endswith("RENAMED/3dvault/library"), f"found again after rename: {s['library_folder']}")
ok(c.get(f"/files/{fid}/download").content == original, "download works again")
time.sleep(8)
summary = c.get("/jobs/summary").json()["counts"]
ok(summary.get("queued", 0) == 0 and summary.get("error", 0) == errors_before, f"waiting jobs ran once it was back: {summary}")

# Move back to internal storage; the old internal copy is brought up to date.
r = c.post("/storage/move", json={"target": "internal"})
ok(r.status_code == 202, f"move back starts: {r.text}")
s = wait_move()
ok(s["move"]["phase"] == "done" and not s["on_drive"], f"back on internal: {s['move']}")
ok((SP / "library" / new_slug).is_dir(), "model made on the drive came back")
ok(c.get(f"/files/{fid}/download").content == original, "download from internal again")
r = c.post("/storage/delete-old")
ok(r.status_code == 200 and not (media / "RENAMED/3dvault/library").exists(), f"old drive copy deleted: {r.text}")
ok((media / "RENAMED" / ".3dvault-drive").exists(), "drive itself left alone apart from its 3dvault folder")
ok((SP / "library" / new_slug).is_dir() and len(list((SP / "library").iterdir())) >= 10, "internal library intact")
print("ALL PASSED")
