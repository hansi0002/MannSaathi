"""Edge cases: bad input, wrong ids, finished sessions, odd files, unsafe text. Runs offline (no API keys)."""
import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(_tmp, "edge.db").replace("\\", "/")
os.environ["QDRANT_PATH"] = os.path.join(_tmp, "qdrant")
for k in ("GROQ_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY"):
    os.environ[k] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import rules  # noqa: E402
from app.main import app  # noqa: E402

c = TestClient(app)


def new(lang="en", mode="quick", code="EDGE"):
    return c.post("/api/screenings", json={"language": lang, "mode": mode, "participant_code": code}).json()


def msg(sid, text="", choice=None):
    body = {"text": text} if choice is None else {"text": text, "choice": choice}
    return c.post(f"/api/screenings/{sid}/messages", json=body)


# ---------------------------------------------------------------- input validation
def test_empty_message_is_rejected():
    sid = new()["screening_id"]
    assert msg(sid, "   ").status_code == 422


def test_very_long_message_is_rejected():
    sid = new()["screening_id"]
    assert msg(sid, "a" * 2001).status_code == 422


def test_unknown_session_returns_404():
    assert msg("does-not-exist", "hello").status_code == 404


def test_unknown_language_and_mode_fall_back_to_safe_defaults():
    r = new(lang="fr", mode="weird")
    assert r["status"] == "consent" and r["progress"]["total"] == 16  # English, full check-up
    assert "Shall we begin" in r["reply"]


def test_blank_participant_code_becomes_anon():
    rows = c.get("/api/admin/screenings").json()
    new(code="   ")
    rows = c.get("/api/admin/screenings").json()
    assert rows[0]["participant_code"] == "ANON"


def test_too_short_question_and_too_long_tts_are_rejected():
    assert c.post("/api/ask", json={"question": "a"}).status_code == 422
    assert c.get("/api/tts", params={"text": "x" * 1501}).status_code == 422


def test_stt_without_audio_file_is_rejected():
    assert c.post("/api/stt").status_code in (422, 503)


# ---------------------------------------------------------------- conversation edge cases
def test_unclear_consent_is_asked_again_then_no_declines():
    sid = new()["screening_id"]
    r = msg(sid, "hmm what?").json()
    assert r["status"] == "consent" and len(r["options"]) == 2
    r = msg(sid, "nahi").json()
    assert r["status"] == "declined"
    # anything after declining gets a polite "finished" reply, never an error
    r = msg(sid, "hello again").json()
    assert r["status"] == "declined" and "complete" in r["reply"].lower()


def test_invalid_choice_value_is_treated_as_unclear_not_crash():
    sid = new()["screening_id"]
    msg(sid, choice="yes")
    r = msg(sid, choice="7").json()
    assert r["item_id"] == "PHQ9_1" and len(r["options"]) == 4  # re-asked with options


def test_gibberish_three_times_then_tap_options_prompt():
    sid = new()["screening_id"]
    msg(sid, choice="yes")
    for _ in range(3):
        r = msg(sid, "asdfgh").json()
    assert r["item_id"] == "PHQ9_1" and "tap" in r["reply"].lower()
    r = msg(sid, choice="2").json()
    assert r["item_id"] == "PHQ9_2"


def test_emoji_only_answer_does_not_crash():
    sid = new()["screening_id"]
    msg(sid, choice="yes")
    assert msg(sid, "😔😔").status_code == 200


def test_message_after_completion_does_not_change_scores():
    sid = new()["screening_id"]
    msg(sid, choice="yes")
    for a in ["3", "3", "0", "0"]:
        r = msg(sid, choice=a).json()
    assert r["status"] == "done" and r["result"]["depression"]["total"] == 6
    r = msg(sid, choice="0").json()
    assert r["status"] == "done"
    d = c.get(f"/api/admin/screenings/{sid}").json()
    assert d["phq_total"] == 6 and len(d["responses"]) == 4


def test_tapping_nonzero_on_question_9_triggers_safety():
    sid = new(mode="full")["screening_id"]
    msg(sid, choice="yes")
    for _ in range(8):
        r = msg(sid, choice="0").json()
    assert r["item_id"] == "PHQ9_9"
    r = msg(sid, choice="1").json()
    assert r["risk"] and r["flagged"] and "14416" in r["reply"]


def test_risk_words_flag_even_on_unrelated_question():
    sid = new()["screening_id"]
    msg(sid, choice="yes")
    r = msg(sid, "I want to die").json()  # said during question 1 (interest/pleasure)
    assert r["risk"] and r["flagged"]


def test_all_zero_answers_give_minimal_and_no_advice_to_worry():
    sid = new(mode="full")["screening_id"]
    msg(sid, choice="yes")
    for _ in range(16):
        r = msg(sid, choice="0").json()
    res = r["result"]
    assert res["depression"]["severity"] == "minimal" and res["anxiety"]["severity"] == "minimal"
    assert res["flagged"] is False


def test_all_max_answers_give_severe_scores():
    sid = new(mode="full")["screening_id"]
    msg(sid, choice="yes")
    for _ in range(16):
        r = msg(sid, choice="3").json()
    res = r["result"]
    assert res["depression"]["total"] == 27 and res["depression"]["severity"] == "severe"
    assert res["anxiety"]["total"] == 21 and res["anxiety"]["severity"] == "severe"


@pytest.mark.parametrize("total,band", [(0, "minimal"), (4, "minimal"), (5, "mild"), (9, "mild"), (10, "moderate"),
                                        (14, "moderate"), (15, "moderately severe"), (19, "moderately severe"),
                                        (20, "severe"), (27, "severe")])
def test_phq9_band_boundaries(total, band):
    from app import instruments as ins
    assert ins.band(total, ins.PHQ9_BANDS) == band


# ---------------------------------------------------------------- rule scorer corner cases
@pytest.mark.parametrize("text,score", [
    ("kabhi kabhi neend nahi aati", 1),   # negation word inside a "several days" answer
    ("kabhi nahi", 0),
    ("I mean, sometimes", 1),
    ("not at all", 0),
    ("3", 3),
    ("NEARLY EVERY DAY!!!", 3),
    ("ज़्यादातर दिन", 2),
])
def test_rule_scorer_corner_cases(text, score):
    assert rules.score_answer(text)[0] == score


@pytest.mark.parametrize("text", ["what does this mean?", "kuch din ka matlab?", "explain please"])
def test_questions_are_not_scored(text):
    from app import llm
    assert llm.interpret_with_rules(text)["intent"] == "question"


# ---------------------------------------------------------------- knowledge base uploads
def test_upload_rejects_bad_files():
    bad_type = c.post("/api/admin/kb/documents", files={"file": ("virus.exe", b"MZ", "application/octet-stream")})
    empty = c.post("/api/admin/kb/documents", files={"file": ("empty.txt", b"   ", "text/plain")})
    broken_pdf = c.post("/api/admin/kb/documents", files={"file": ("broken.pdf", b"not a pdf", "application/pdf")})
    big = c.post("/api/admin/kb/documents", files={"file": ("big.txt", b"a" * (10 * 1024 * 1024 + 1), "text/plain")})
    assert (bad_type.status_code, empty.status_code, broken_pdf.status_code, big.status_code) == (422, 422, 422, 413)


def test_upload_strips_folder_paths_from_file_name():
    r = c.post("/api/admin/kb/documents", files={"file": ("../../evil.md", b"# T\n\n## S\nhello zebra", "text/markdown")})
    assert r.status_code == 200 and r.json()["source"] == "evil.md"
    assert not os.path.exists(os.path.join(_tmp, "..", "evil.md"))
    c.delete("/api/admin/kb/documents/evil.md")


def test_reuploading_same_file_replaces_instead_of_duplicating():
    doc = b"# T\n\n## One\nalpha quokka\n\n## Two\nbeta quokka\n"
    c.post("/api/admin/kb/documents", files={"file": ("dup.md", doc, "text/markdown")})
    c.post("/api/admin/kb/documents", files={"file": ("dup.md", doc, "text/markdown")})
    docs = {d["source"]: d for d in c.get("/api/admin/kb/documents").json()["documents"]}
    assert docs["dup.md"]["chunks"] == 2
    c.delete("/api/admin/kb/documents/dup.md")


def test_deleting_unknown_document_returns_404():
    assert c.delete("/api/admin/kb/documents/nope.pdf").status_code == 404


def test_built_in_helpline_filter_in_answers():
    from app.rag import localise_helplines
    assert "988" not in localise_helplines("Call 911 now. Stay safe.", "hi")


# ---------------------------------------------------------------- unsafe text (XSS) is stored as plain text
def test_html_in_answers_and_codes_is_stored_raw_for_safe_escaping():
    sid = new(code="<script>x</script>")["screening_id"]
    msg(sid, choice="yes")
    msg(sid, "<img src=x onerror=alert(1)>")
    d = c.get(f"/api/admin/screenings/{sid}").json()
    # the API returns text; the dashboard escapes it before display (esc() in admin.js), the chat uses textContent
    assert d["participant_code"] == "<SCRIPT>X</SCRIPT>"
    assert any("<img" in t["text"] for t in d["turns"])


def test_csv_export_handles_commas_quotes_and_hindi():
    sid = new(lang="hi", code="CSV")["screening_id"]
    msg(sid, choice="yes")
    msg(sid, 'haan, "kabhi kabhi" थोड़ा')
    text = c.get("/api/admin/export/responses.csv").text
    import csv
    import io
    rows = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
    assert any('haan, "kabhi kabhi" थोड़ा' in row for row in rows)


# ---------------------------------------------------------------- resume after page refresh
def test_state_lets_a_refreshed_page_continue_mid_checkin():
    sid = new(lang="hi")["screening_id"]
    msg(sid, choice="yes")
    msg(sid, choice="2")
    st = c.get(f"/api/screenings/{sid}").json()
    assert st["status"] == "active" and st["item_id"] == "PHQ9_2" and st["language"] == "hi"
    assert st["progress"] == {"current": 1, "total": 4} and len(st["options"]) == 4
    assert [t["role"] for t in st["turns"]] == ["agent", "user", "agent", "user", "agent"]
    # continuing after "refresh" works exactly as before
    for a in ["1", "0", "0"]:
        r = msg(sid, choice=a).json()
    assert r["status"] == "done"
    done = c.get(f"/api/screenings/{sid}").json()
    assert done["result"]["depression"]["total"] == 3 and done["options"] == []


def test_state_before_consent_and_unknown_id():
    sid = new()["screening_id"]
    st = c.get(f"/api/screenings/{sid}").json()
    assert st["status"] == "consent" and [o["value"] for o in st["options"]] == ["yes", "no"]
    assert c.get("/api/screenings/nope").status_code == 404


def test_reading_state_does_not_change_the_conversation():
    sid = new()["screening_id"]
    before = len(c.get(f"/api/screenings/{sid}").json()["turns"])
    c.get(f"/api/screenings/{sid}")
    assert len(c.get(f"/api/screenings/{sid}").json()["turns"]) == before
