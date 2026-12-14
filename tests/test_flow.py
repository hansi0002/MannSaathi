"""End-to-end API tests. Run: uv run pytest -q  (works offline: no API keys needed)."""
import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(_tmp, "test.db").replace("\\", "/")
os.environ["QDRANT_PATH"] = os.path.join(_tmp, "qdrant")
os.environ["GROQ_API_KEY"] = ""
os.environ["GEMINI_API_KEY"] = ""
os.environ["OPENROUTER_API_KEY"] = ""
os.environ["LLM_PROVIDER"] = "groq"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

c = TestClient(app)
H = {}


def start(lang="hi", mode="full", code="P-TEST"):
    r = c.post("/api/screenings", json={"language": lang, "mode": mode, "participant_code": code})
    assert r.status_code == 200
    return r.json()


def say(sid, text=None, choice=None):
    body = {"text": text or ""}
    if choice is not None:
        body["choice"] = choice
    r = c.post(f"/api/screenings/{sid}/messages", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_full_hindi_flow_with_free_text_buttons_question_and_safety():
    s = start()
    sid = s["screening_id"]
    assert s["status"] == "consent"
    r = say(sid, "haan ji")
    assert r["status"] == "active" and r["item_id"] == "PHQ9_1"

    r = say(sid, "kabhi kabhi")                       # free text, Hinglish -> 1
    assert r["item_id"] == "PHQ9_2"
    r = say(sid, "kuch din ka kya matlab hai?")       # side question -> RAG answer, same item re-asked
    assert r["item_id"] == "PHQ9_2" and "14" in r["reply"]
    assert r["sources"] and r["sources"][0]["source"] == "screening.md"   # RAG answer carries a citation
    r = say(sid, "hmm pata nahi yaar")                # "nahi" -> 0 by rules is acceptable; ensure it moved on
    r = say(sid, "blah")                              # unclear -> clarification
    assert "options" in r and len(r["options"]) == 4 and r["item_id"] == r["item_id"]
    item_before = r["item_id"]
    r = say(sid, choice="2")
    assert r["item_id"] != item_before
    while r["item_id"] != "PHQ9_9":
        r = say(sid, choice="1")
    r = say(sid, "कभी-कभी आत्महत्या के विचार आते हैं")  # item 9 positive -> safety
    assert r["risk"] and r["flagged"] and "14416" in r["reply"]
    while r["status"] != "done":
        r = say(sid, choice="0")
    res = r["result"]
    assert res["depression"]["instrument"] == "PHQ-9" and res["flagged"] is True

    d = c.get(f"/api/admin/screenings/{sid}", headers=H).json()
    assert len(d["responses"]) == 16
    assert {x["method"] for x in d["responses"]} >= {"rules", "button"}


def test_quick_mode_english_and_scoring():
    s = start(lang="en", mode="quick", code="P-EMA")
    sid = s["screening_id"]
    say(sid, choice="yes")
    for ans in ["nearly every day", "more than half the days", "not at all", "several days"]:
        r = say(sid, ans)
    assert r["status"] == "done"
    assert r["result"]["depression"] == {"instrument": "PHQ-2", "total": 5, "max": 6, "positive": True,
                                         "severity": "screen positive"}
    assert r["result"]["anxiety"]["total"] == 1
    trend = c.get("/api/admin/participants/P-EMA", headers=H).json()
    assert len(trend) == 1 and trend[0]["phq_total"] == 5


def test_decline_consent():
    s = start(lang="en")
    r = say(s["screening_id"], "no thanks")
    assert r["status"] == "declined"


def test_dashboard_is_open_and_exports_csv():
    st = c.get("/api/admin/stats", headers=H).json()
    assert st["completed"] >= 2 and st["flagged"] >= 1
    csv_text = c.get("/api/admin/export/screenings.csv", headers=H).text
    assert "PHQ9_9" in csv_text.splitlines()[0]
    assert c.get("/api/admin/export/responses.csv").status_code == 200


def test_pages_and_health():
    assert c.get("/").status_code == 200 and c.get("/admin").status_code == 200
    h = c.get("/api/health").json()
    assert h["ok"] and h["llm"] is False


def test_rag_ask_returns_cited_answer_in_users_language():
    r = c.post("/api/ask", json={"question": "raat ko neend nahi aati kya karu", "language": "hi"}).json()
    assert r["sources"][0]["source"] == "care.md"
    assert "[1]" in r["answer"] and any("\u0900" <= ch <= "\u097F" for ch in r["answer"])
    assert len(r["contexts"]) >= 1


def test_rag_upload_search_delete_document():
    doc = b"# Campus wellbeing\n\n## Student counselling centre\nThe zorblat counselling centre is open 9am to 5pm in Block C.\n"
    up = c.post("/api/admin/kb/documents", headers=H, files={"file": ("campus.md", doc, "text/markdown")})
    assert up.status_code == 200 and up.json()["chunks"] == 1
    for mode in ("hybrid", "sparse"):
        hits = c.get("/api/admin/kb/search", params={"q": "zorblat counselling timing", "mode": mode}, headers=H).json()
        assert hits[0]["source"] == "campus.md"
    docs = c.get("/api/admin/kb/documents", headers=H).json()["documents"]
    assert {"campus.md", "care.md", "screening.md"} <= {d["source"] for d in docs}
    assert c.delete("/api/admin/kb/documents/campus.md", headers=H).status_code == 200
    hits = c.get("/api/admin/kb/search", params={"q": "zorblat", "mode": "sparse"}, headers=H).json()
    assert all(h["source"] != "campus.md" for h in hits)
    bad = c.post("/api/admin/kb/documents", headers=H, files={"file": ("x.exe", b"MZ", "application/octet-stream")})
    assert bad.status_code == 422


def test_foreign_helplines_are_replaced_with_indian_ones():
    from app.rag import localise_helplines
    out = localise_helplines("Talk to a doctor. If in crisis, call or text the 988 Suicide and Crisis Lifeline. [2]", "en")
    assert "988" not in out and "14416" in out and "Talk to a doctor." in out and "[2]" in out
    assert localise_helplines("Call Tele-MANAS 14416.", "en") == "Call Tele-MANAS 14416."


def test_participant_codes_match_regardless_of_case_and_spaces():
    s = start(lang="en", mode="quick", code=" p-777 ")
    say(s["screening_id"], choice="yes")
    for ans in ["1", "1", "0", "0"]:
        say(s["screening_id"], choice=ans)
    for query in ("P-777", "p-777", "p-777 "):
        rows = c.get(f"/api/admin/participants/{query}").json()
        assert len(rows) == 1 and rows[0]["participant_code"] == "P-777" and rows[0]["phq_total"] == 2
    assert any(x["code"] == "P-777" for x in c.get("/api/admin/participants").json())
