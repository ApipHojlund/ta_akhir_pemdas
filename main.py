import json
import os
import sqlite3
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles


ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("SCM_DATA_DIR", ROOT_DIR / "data")).resolve()
IMAGE_DIR = DATA_DIR / "images"
DATABASE_PATH = DATA_DIR / "smart_city.db"
LAYOUT_PATH = ROOT_DIR / "layout.smart-city.json"
MAX_IMAGE_BYTES = 8 * 1024 * 1024
CHANGE_THRESHOLD_PERCENT = float(os.getenv("SCM_CHANGE_THRESHOLD_PERCENT", "5"))
ZONES = {
    "A": "Jalan raya dan trotoar",
    "B": "Taman kota",
    "C": "Permukiman",
    "D": "Gedung",
    "E": "Fasilitas umum",
}


def connect_db() -> sqlite3.Connection:
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_database() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    with connect_db() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS zones (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'bersih',
                baseline_path TEXT,
                latest_path TEXT,
                latest_change_percent REAL NOT NULL DEFAULT 0,
                updated_at TEXT
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
                id TEXT PRIMARY KEY,
                zone_id TEXT NOT NULL REFERENCES zones(id),
                event_type TEXT NOT NULL,
                change_percent REAL NOT NULL DEFAULT 0,
                before_path TEXT,
                after_path TEXT,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.executemany(
            "INSERT OR IGNORE INTO zones (id, name) VALUES (?, ?)",
            ZONES.items(),
        )


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    yield


app = FastAPI(
    title="Smart City Miniature API",
    description="API pemantauan kebersihan miniatur kota berbasis gambar.",
    version="1.0.0",
    lifespan=lifespan,
)


def timestamp_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_zone_or_404(zone_id: str) -> sqlite3.Row:
    with connect_db() as connection:
        zone = connection.execute(
            "SELECT * FROM zones WHERE id = ?", (zone_id.upper(),)
        ).fetchone()
    if zone is None:
        raise HTTPException(status_code=404, detail="Zona tidak ditemukan.")
    return zone


async def decode_upload(image: UploadFile) -> np.ndarray:
    content = await image.read(MAX_IMAGE_BYTES + 1)
    if len(content) > MAX_IMAGE_BYTES:
        raise HTTPException(
            status_code=413, detail="Ukuran gambar maksimal adalah 8 MB."
        )
    decoded = cv2.imdecode(np.frombuffer(content, dtype=np.uint8), cv2.IMREAD_COLOR)
    if decoded is None:
        raise HTTPException(
            status_code=400, detail="File tidak dapat dibaca sebagai gambar."
        )
    return decoded


def store_image(image: np.ndarray) -> str:
    filename = f"{uuid.uuid4().hex}.jpg"
    destination = IMAGE_DIR / filename
    success, encoded = cv2.imencode(".jpg", image)
    if not success:
        raise HTTPException(status_code=500, detail="Gagal menyimpan gambar.")
    destination.write_bytes(encoded.tobytes())
    return str(destination)


def compare_images(baseline: np.ndarray, current: np.ndarray) -> float:
    height, width = baseline.shape[:2]
    current = cv2.resize(current, (width, height))
    baseline_gray = cv2.cvtColor(baseline, cv2.COLOR_BGR2GRAY)
    current_gray = cv2.cvtColor(current, cv2.COLOR_BGR2GRAY)
    baseline_gray = cv2.GaussianBlur(baseline_gray, (5, 5), 0)
    current_gray = cv2.GaussianBlur(current_gray, (5, 5), 0)
    difference = cv2.absdiff(baseline_gray, current_gray)
    _, changed_pixels = cv2.threshold(difference, 30, 255, cv2.THRESH_BINARY)
    return float(np.count_nonzero(changed_pixels) * 100 / changed_pixels.size)


def zone_response(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "status": row["status"],
        "has_baseline": row["baseline_path"] is not None,
        "latest_image_url": (
            f"/api/zones/{row['id']}/latest-image"
            if row["latest_path"]
            else None
        ),
        "baseline_image_url": (
            f"/api/zones/{row['id']}/baseline-image"
            if row["baseline_path"]
            else None
        ),
        "latest_change_percent": row["latest_change_percent"],
        "updated_at": row["updated_at"],
    }


def event_response(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "zone_id": row["zone_id"],
        "zone_name": row["zone_name"],
        "event_type": row["event_type"],
        "change_percent": row["change_percent"],
        "before_image_url": (
            f"/api/events/{row['id']}/before" if row["before_path"] else None
        ),
        "after_image_url": f"/api/events/{row['id']}/after",
        "message": row["message"],
        "created_at": row["created_at"],
    }


def fetch_events(limit: int = 20) -> list[dict]:
    with connect_db() as connection:
        rows = connection.execute(
            """
            SELECT events.*, zones.name AS zone_name
            FROM events JOIN zones ON zones.id = events.zone_id
            ORDER BY events.created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [event_response(row) for row in rows]


def record_event(
    zone_id: str,
    event_type: str,
    change_percent: float,
    before_path: str | None,
    after_path: str,
    message: str,
) -> str:
    event_id = uuid.uuid4().hex
    created_at = timestamp_now()
    with connect_db() as connection:
        connection.execute(
            """
            INSERT INTO events
                (id, zone_id, event_type, change_percent, before_path,
                 after_path, message, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                zone_id,
                event_type,
                change_percent,
                before_path,
                after_path,
                message,
                created_at,
            ),
        )
    return event_id


def get_image_path(zone_id: str, column: str) -> Path:
    allowed_columns = {"baseline_path", "latest_path"}
    if column not in allowed_columns:
        raise ValueError(f"Kolom gambar tidak valid: {column}")
    zone = get_zone_or_404(zone_id)
    image_path = zone[column]
    if image_path is None:
        raise HTTPException(status_code=404, detail="Gambar belum tersedia.")
    return Path(image_path)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "service": "smart-city-miniature"}


@app.get("/api/layout")
def layout() -> dict:
    return json.loads(LAYOUT_PATH.read_text(encoding="utf-8"))


@app.get("/api/zones")
def list_zones() -> list[dict]:
    with connect_db() as connection:
        rows = connection.execute("SELECT * FROM zones ORDER BY id").fetchall()
    return [zone_response(row) for row in rows]


@app.get("/api/dashboard")
def dashboard() -> dict:
    zones = list_zones()
    events = fetch_events(8)
    return {
        "zones": zones,
        "events": events,
        "summary": {
            "total_zones": len(zones),
            "clean_zones": sum(zone["status"] == "bersih" for zone in zones),
            "alert_zones": sum(zone["status"] == "perlu_diperiksa" for zone in zones),
            "without_baseline": sum(not zone["has_baseline"] for zone in zones),
        },
        "threshold_percent": CHANGE_THRESHOLD_PERCENT,
    }


@app.get("/api/events")
def list_events(limit: int = 20) -> list[dict]:
    if not 1 <= limit <= 100:
        raise HTTPException(
            status_code=422, detail="Parameter limit harus di antara 1 dan 100."
        )
    return fetch_events(limit)


@app.post("/api/zones/{zone_id}/baseline", status_code=201)
async def set_baseline(zone_id: str, image: UploadFile = File(...)) -> dict:
    zone = get_zone_or_404(zone_id)
    decoded = await decode_upload(image)
    image_path = store_image(decoded)
    previous_path = zone["baseline_path"]
    now = timestamp_now()
    with connect_db() as connection:
        connection.execute(
            """
            UPDATE zones SET status = 'bersih', baseline_path = ?,
                latest_path = ?, latest_change_percent = 0, updated_at = ?
            WHERE id = ?
            """,
            (image_path, image_path, now, zone["id"]),
        )
    record_event(
        zone["id"],
        "baseline",
        0,
        previous_path,
        image_path,
        f"Baseline bersih Zona {zone['id']} berhasil diperbarui.",
    )
    return {"message": "Baseline berhasil disimpan.", "zone_id": zone["id"]}


@app.post("/api/captures/{zone_id}", status_code=201)
async def create_capture(zone_id: str, image: UploadFile = File(...)) -> dict:
    zone = get_zone_or_404(zone_id)
    decoded = await decode_upload(image)
    image_path = store_image(decoded)
    now = timestamp_now()
    if zone["baseline_path"] is None:
        with connect_db() as connection:
            connection.execute(
                """
                UPDATE zones SET status = 'bersih', baseline_path = ?,
                    latest_path = ?, latest_change_percent = 0, updated_at = ?
                WHERE id = ?
                """,
                (image_path, image_path, now, zone["id"]),
            )
        event_type = "baseline"
        change_percent = 0.0
        message = f"Gambar pertama Zona {zone['id']} disimpan sebagai baseline."
        before_path = None
    else:
        baseline = cv2.imread(zone["baseline_path"])
        if baseline is None:
            raise HTTPException(
                status_code=500, detail="File baseline tidak dapat dibaca."
            )
        change_percent = compare_images(baseline, decoded)
        is_alert = change_percent >= CHANGE_THRESHOLD_PERCENT
        status = "perlu_diperiksa" if is_alert else "bersih"
        event_type = "perubahan" if is_alert else "normal"
        message = (
            f"Perubahan terdeteksi di Zona {zone['id']}."
            if is_alert
            else f"Tidak ada perubahan signifikan di Zona {zone['id']}."
        )
        before_path = zone["baseline_path"]
        with connect_db() as connection:
            connection.execute(
                """
                UPDATE zones SET status = ?, latest_path = ?,
                    latest_change_percent = ?, updated_at = ?
                WHERE id = ?
                """,
                (status, image_path, change_percent, now, zone["id"]),
            )
    event_id = record_event(
        zone["id"],
        event_type,
        change_percent,
        before_path,
        image_path,
        message,
    )
    return {
        "event_id": event_id,
        "zone_id": zone["id"],
        "event_type": event_type,
        "status": "perlu_diperiksa" if event_type == "perubahan" else "bersih",
        "change_percent": round(change_percent, 2),
        "threshold_percent": CHANGE_THRESHOLD_PERCENT,
        "message": message,
    }


@app.get("/api/zones/{zone_id}/baseline-image")
def baseline_image(zone_id: str) -> FileResponse:
    return FileResponse(get_image_path(zone_id, "baseline_path"), media_type="image/jpeg")


@app.get("/api/zones/{zone_id}/latest-image")
def latest_image(zone_id: str) -> FileResponse:
    return FileResponse(get_image_path(zone_id, "latest_path"), media_type="image/jpeg")


@app.get("/api/events/{event_id}/{kind}")
def event_image(event_id: str, kind: str) -> FileResponse:
    if kind not in {"before", "after"}:
        raise HTTPException(status_code=404, detail="Jenis gambar tidak ditemukan.")
    column = "before_path" if kind == "before" else "after_path"
    with connect_db() as connection:
        row = connection.execute(
            f"SELECT {column} FROM events WHERE id = ?", (event_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Riwayat tidak ditemukan.")
    if row[column] is None:
        raise HTTPException(status_code=404, detail="Gambar pembanding tidak tersedia.")
    return FileResponse(Path(row[column]), media_type="image/jpeg")


app.mount("/", StaticFiles(directory=ROOT_DIR / "static", html=True), name="static")
