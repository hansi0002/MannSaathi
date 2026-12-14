"""FastAPI app: screening API, speech endpoints, admin/research dashboard API and CSV export."""
import csv
import io
import logging
import threading
from collections import Counter
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response as RawResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import func
from starlette.concurrency import run_in_threadpool

from . import config, engine, llm, rag, speech
from . import instruments as ins
from .db import Response, Screening, SessionLocal, Turn, init_db

logging.basicConfig(level=logging.INFO)
init_db()


@asynccontextmanager
async def lifespan(_app):
    # Index knowledge/ and load the embedding model in the background so the server starts instantly.
    threading.Thread(target=rag.kb, daemon=True).start()
    yield


app = FastAPI(title="MannSaathi: multilingual voice screening agent", version="0.2.0", lifespan=lifespan)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ---------------------------------------------------------------- screening
class StartIn(BaseModel):
    language: str = "en"
    mode: str = "full"
    participant_code: str | None = None


class MessageIn(BaseModel):
    text: str = Field(default="", max_length=2000)
    choice: str | None = None


@app.get("/api/health")
def health():
    chain = llm.chain_info()
    return {"ok": True, "llm": llm.available(), "llm_provider": chain[0].split(":")[0] if chain else None,
            "llm_model": chain[0].split(":", 1)[1] if chain else None, "llm_fallbacks": chain[1:],
            "stt": speech.stt_available(), "tts": config.TTS_ENABLED}


@app.post("/api/screenings")
def start_screening(body: StartIn, db=Depends(get_db)):
    return engine.start(db, body.language, body.mode, body.participant_code)


@app.get("/api/screenings/{sid}")
def get_screening(sid: str, db=Depends(get_db)):
    """Current state + conversation so far, so a refreshed page can continue the same check-in."""
    scr = db.get(Screening, sid)
    if not scr:
        raise HTTPException(404, "Screening not found")
    return engine.state(db, scr)


@app.post("/api/screenings/{sid}/messages")
def send_message(sid: str, body: MessageIn, db=Depends(get_db)):
    scr = db.get(Screening, sid)
    if not scr:
        raise HTTPException(404, "Screening not found")
    if not body.text.strip() and body.choice is None:
        raise HTTPException(422, "Send text or a choice")
    return engine.handle(db, scr, body.text, body.choice)


# ---------------------------------------------------------------- RAG
class AskIn(BaseModel):
    question: str = Field(..., min_length=2, max_length=1000)
    language: str = "en"


@app.post("/api/ask")
def ask(body: AskIn):
    """Grounded Q&A over the knowledge base, with numbered source citations."""
    return rag.answer(body.question, body.language if body.language in ("en", "hi") else "en")


@app.get("/api/admin/kb/documents")
def kb_documents():
    kb = rag.kb()
    return {"documents": kb.documents(), "dense_enabled": kb.dense_ok, "embed_model": config.EMBED_MODEL,
            "store": config.QDRANT_URL or f"local:{config.QDRANT_PATH.name}"}


@app.get("/api/admin/kb/search")
def kb_search(q: str = Query(..., min_length=1, max_length=500), mode: str = "hybrid", k: int = 5):
    if mode not in ("hybrid", "dense", "sparse"):
        raise HTTPException(422, "mode must be hybrid, dense or sparse")
    return rag.kb().search(q, k=min(k, 20), mode=mode)


ALLOWED_UPLOADS = (".md", ".txt", ".pdf")


@app.post("/api/admin/kb/documents")
async def kb_upload(file: UploadFile = File(...)):
    name = (file.filename or "").replace("\\", "/").split("/")[-1]
    if not name.lower().endswith(ALLOWED_UPLOADS):
        raise HTTPException(422, f"Allowed: {', '.join(ALLOWED_UPLOADS)}")
    data = await file.read()
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(413, "Max 10 MB")
    try:
        text, is_md = rag.extract_text(name, data)
    except Exception:
        raise HTTPException(422, "Could not read this file")
    if not text.strip():
        raise HTTPException(422, "No text found (scanned PDFs need OCR first)")
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    (config.UPLOAD_DIR / name).write_bytes(data)
    n = await run_in_threadpool(rag.kb().add_document, name, text, is_md, "upload")
    return {"source": name, "chunks": n}


@app.delete("/api/admin/kb/documents/{source}")
def kb_delete(source: str):
    kb = rag.kb()
    if not any(d["source"] == source for d in kb.documents()):
        raise HTTPException(404)
    kb.delete_document(source)
    (config.UPLOAD_DIR / source).unlink(missing_ok=True)
    return {"deleted": source}


# ---------------------------------------------------------------- speech
@app.post("/api/stt")
async def stt(audio: UploadFile = File(...), language: str | None = Form(default=None)):
    if not speech.stt_available():
        raise HTTPException(503, "Server STT not configured; use browser speech recognition")
    data = await audio.read()
    if len(data) > 15 * 1024 * 1024:
        raise HTTPException(413, "Audio too large")
    try:
        text = await run_in_threadpool(speech.transcribe, data, audio.filename or "audio.webm", language)
    except Exception as exc:
        logging.warning("STT failed: %s", exc)
        raise HTTPException(502, "Transcription failed")
    return {"text": text}


@app.get("/api/tts")
async def tts(text: str = Query(..., max_length=1500), lang: str = "en"):
    if not config.TTS_ENABLED:
        raise HTTPException(503, "TTS disabled")
    try:
        audio = await speech.synthesize(text, lang)
    except Exception as exc:
        logging.warning("TTS failed: %s", exc)
        raise HTTPException(503, "TTS unavailable; use browser voice")
    return RawResponse(audio, media_type="audio/mpeg")


# ---------------------------------------------------------------- admin / research
def _row(s: Screening) -> dict:
    return {"id": s.id, "participant_code": s.participant_code, "language": s.language, "mode": s.mode,
            "status": s.status, "flagged": s.flagged, "phq_total": s.phq_total, "gad_total": s.gad_total,
            "created_at": s.created_at.isoformat() if s.created_at else None,
            "completed_at": s.completed_at.isoformat() if s.completed_at else None}


@app.get("/api/admin/screenings")
def list_screenings(db=Depends(get_db), limit: int = 200):
    rows = db.query(Screening).order_by(Screening.created_at.desc()).limit(min(limit, 1000)).all()
    return [_row(s) for s in rows]


@app.get("/api/admin/screenings/{sid}")
def screening_detail(sid: str, db=Depends(get_db)):
    s = db.get(Screening, sid)
    if not s:
        raise HTTPException(404)
    turns = db.query(Turn).filter(Turn.screening_id == sid).order_by(Turn.id).all()
    resps = db.query(Response).filter(Response.screening_id == sid).order_by(Response.id).all()
    return {**_row(s),
            "turns": [{"role": t.role, "text": t.text, "item_id": t.item_id} for t in turns],
            "responses": [{"item_id": r.item_id, "score": r.score, "confidence": r.confidence,
                           "method": r.method, "answer_text": r.answer_text, "risk": r.risk} for r in resps]}


@app.get("/api/admin/stats")
def stats(db=Depends(get_db)):
    all_s = db.query(Screening).all()
    done_full = [s for s in all_s if s.status == "done" and s.mode == "full"]
    phq_sev = Counter(ins.band(s.phq_total or 0, ins.PHQ9_BANDS) for s in done_full)
    gad_sev = Counter(ins.band(s.gad_total or 0, ins.GAD7_BANDS) for s in done_full)
    methods = Counter(m for (m,) in db.query(Response.method).all())
    return {
        "total": len(all_s),
        "completed": sum(s.status == "done" for s in all_s),
        "declined": sum(s.status == "declined" for s in all_s),
        "flagged": sum(s.flagged for s in all_s),
        "by_language": dict(Counter(s.language for s in all_s)),
        "phq_severity": {b: phq_sev.get(b, 0) for _, b in ins.PHQ9_BANDS},
        "gad_severity": {b: gad_sev.get(b, 0) for _, b in ins.GAD7_BANDS},
        "scoring_method": dict(methods),
    }


@app.get("/api/admin/participants")
def participant_codes(db=Depends(get_db)):
    """Known participant codes with their number of completed check-ins (for search suggestions)."""
    counts = Counter(s.participant_code.upper() for s in db.query(Screening).filter(Screening.status == "done"))
    return [{"code": c, "completed": n} for c, n in sorted(counts.items()) if c != "ANON"]


@app.get("/api/admin/participants/{code}")
def participant_trend(code: str, db=Depends(get_db)):
    """Longitudinal view: every completed screening/check-in for one anonymous participant code (any letter case)."""
    wanted = "".join(code.split()).upper()
    rows = (db.query(Screening).filter(func.upper(Screening.participant_code) == wanted, Screening.status == "done")
            .order_by(Screening.completed_at).all())
    return [_row(s) for s in rows]


def _csv(rows: list[list], header: list[str]) -> StreamingResponse:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows(rows)
    return StreamingResponse(iter(["﻿" + buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=export.csv"})


@app.get("/api/admin/export/screenings.csv")
def export_screenings(db=Depends(get_db)):
    """One row per screening, one column per item: ready for SPSS / R / pandas."""
    item_ids = [it["id"] for it in ins.ITEMS]
    scores: dict[str, dict[str, int]] = {}
    for r in db.query(Response).all():
        scores.setdefault(r.screening_id, {})[r.item_id] = r.score
    header = ["screening_id", "participant_code", "language", "mode", "status", "flagged",
              "created_at", "completed_at", "phq_total", "gad_total", *item_ids]
    rows = []
    for s in db.query(Screening).order_by(Screening.created_at).all():
        sc = scores.get(s.id, {})
        rows.append([s.id, s.participant_code, s.language, s.mode, s.status, int(s.flagged),
                     s.created_at.isoformat() if s.created_at else "",
                     s.completed_at.isoformat() if s.completed_at else "",
                     s.phq_total if s.phq_total is not None else "", s.gad_total if s.gad_total is not None else "",
                     *[sc.get(i, "") for i in item_ids]])
    return _csv(rows, header)


@app.get("/api/admin/export/responses.csv")
def export_responses(db=Depends(get_db)):
    """Item-level long format with the raw answer text and how it was scored (for evaluation)."""
    header = ["screening_id", "item_id", "score", "confidence", "method", "risk", "answer_text", "created_at"]
    rows = [[r.screening_id, r.item_id, r.score, round(r.confidence, 3), r.method, int(r.risk), r.answer_text,
             r.created_at.isoformat() if r.created_at else ""]
            for r in db.query(Response).order_by(Response.id).all()]
    return _csv(rows, header)


# ---------------------------------------------------------------- frontend
app.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")


@app.get("/")
def index():
    return FileResponse(config.STATIC_DIR / "index.html")


@app.get("/admin")
def admin_page():
    return FileResponse(config.STATIC_DIR / "admin.html")
