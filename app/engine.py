"""Conversation state machine: consent -> items (one at a time) -> result.

The flow is deterministic code. The LLM is only consulted to understand free-text answers
and to answer side questions, so the protocol can never be skipped or reordered by the model.
"""
import uuid

from sqlalchemy.orm import Session

from . import instruments as ins
from . import llm, rag
from .db import Response, Screening, Turn, utcnow

MAX_CLARIFY = 2
CONFIDENCE_THRESHOLD = 0.5

TEXT = {
    "greeting": {
        "en": "Namaste! I'm MannSaathi. I'll ask you {n} short questions about how you have been feeling "
              "over the last 2 weeks. This is a screening, not a diagnosis. Your answers are stored "
              "anonymously for research. You can answer in Hindi or English, and stop at any time. "
              "Shall we begin?",
        "hi": "नमस्ते! मैं मनसाथी हूँ। मैं आपसे पिछले 2 हफ़्तों में आप कैसा महसूस कर रहे हैं, इस बारे में {n} छोटे "
              "सवाल पूछूँगी। यह एक स्क्रीनिंग है, निदान नहीं। आपके जवाब शोध के लिए गुमनाम रूप से सेव होंगे। "
              "आप हिंदी या अंग्रेज़ी में जवाब दे सकते हैं और कभी भी रुक सकते हैं। क्या हम शुरू करें?",
    },
    "consent_again": {"en": "Please say yes to start, or no to stop.",
                      "hi": "शुरू करने के लिए हाँ कहिए, या रुकने के लिए नहीं।"},
    "declined": {"en": "No problem. Thank you for your time. Take care.",
                 "hi": "कोई बात नहीं। आपके समय के लिए धन्यवाद। अपना ख्याल रखिए।"},
    "to_gad": {"en": "Thank you. Now a few questions about worry and anxiety.",
               "hi": "धन्यवाद। अब चिंता और घबराहट के बारे में कुछ सवाल।"},
    "clarify": {"en": "Sorry, I didn't quite get that. Would you say: not at all, several days, "
                      "more than half the days, or nearly every day?",
                "hi": "माफ़ कीजिए, मैं ठीक से समझ नहीं पाई। क्या आप कहेंगे: बिल्कुल नहीं, कुछ दिन, "
                      "आधे से ज़्यादा दिन, या लगभग हर दिन?"},
    "clarify_buttons": {"en": "Please tap one of the options below.",
                        "hi": "कृपया नीचे दिए गए विकल्पों में से एक चुनिए।"},
    "safety": {"en": "Thank you for telling me. Your safety matters most. If you are thinking of hurting "
                     "yourself, please talk to someone right now: call Tele-MANAS at 14416 (free, 24x7), "
                     "or 112 in an emergency. A member of our team will also be alerted.",
               "hi": "मुझे बताने के लिए धन्यवाद। आपकी सुरक्षा सबसे ज़रूरी है। अगर आपको खुद को नुकसान "
                     "पहुँचाने के विचार आ रहे हैं, तो अभी किसी से बात कीजिए: टेली-मानस 14416 (मुफ़्त, 24x7) पर "
                     "कॉल करें, या आपातकाल में 112। हमारी टीम के एक सदस्य को भी सूचना दी जाएगी।"},
    "finished": {"en": "This screening is complete. Please start a new one if you'd like.",
                 "hi": "यह स्क्रीनिंग पूरी हो चुकी है। चाहें तो नई शुरू करें।"},
    "result": {"en": "Thank you for answering all the questions. Your {d_inst} score is {d_total} out of "
                     "{d_max} ({d_sev}), and your {a_inst} score is {a_total} out of {a_max} ({a_sev}). "
                     "This is a screening, not a diagnosis.",
               "hi": "सभी सवालों के जवाब देने के लिए धन्यवाद। आपका {d_inst} स्कोर {d_max} में से {d_total} "
                     "({d_sev}) है, और {a_inst} स्कोर {a_max} में से {a_total} ({a_sev}) है। "
                     "यह एक स्क्रीनिंग है, निदान नहीं।"},
    "advise": {"en": " Your answers suggest it would help to speak with a doctor or counsellor. "
                     "You can call Tele-MANAS at 14416 for free.",
               "hi": " आपके जवाबों से लगता है कि डॉक्टर या काउंसलर से बात करना मददगार होगा। "
                     "आप टेली-मानस 14416 पर मुफ़्त कॉल कर सकते हैं।"},
    "fine": {"en": " Your scores are in the low range. Take care of yourself, and check in again anytime.",
             "hi": " आपके स्कोर कम सीमा में हैं। अपना ख्याल रखिए, और कभी भी फिर से चेक-इन करें।"},
}

YES_NO = {"en": [{"label": "Yes", "value": "yes"}, {"label": "No", "value": "no"}],
          "hi": [{"label": "हाँ", "value": "yes"}, {"label": "नहीं", "value": "no"}]}


def _scale_options(lang: str) -> list[dict]:
    return [{"label": label, "value": str(i)} for i, label in enumerate(ins.SCALE[lang])]


def _log(db: Session, scr: Screening, role: str, text: str, item_id: str | None = None) -> None:
    db.add(Turn(screening_id=scr.id, role=role, text=text, item_id=item_id))


def _reply(db: Session, scr: Screening, text: str, options=None, risk=False, result=None, sources=None) -> dict:
    items = ins.items_for(scr.mode)
    item_id = items[scr.current_index]["id"] if scr.status == "active" and scr.current_index < len(items) else None
    _log(db, scr, "agent", text, item_id)
    db.commit()
    return {
        "screening_id": scr.id, "reply": text, "options": options or [], "status": scr.status,
        "progress": {"current": min(scr.current_index, len(items)), "total": len(items)},
        "risk": risk, "flagged": scr.flagged, "result": result, "item_id": item_id, "sources": sources or [],
    }


def start(db: Session, language: str, mode: str, participant_code: str | None) -> dict:
    lang = language if language in ("en", "hi") else "en"
    mode = mode if mode in ("full", "quick") else "full"
    code = "".join((participant_code or "").split()).upper()[:64] or "ANON"
    scr = Screening(id=str(uuid.uuid4()), participant_code=code,
                    language=lang, mode=mode, status="consent")
    db.add(scr)
    db.flush()
    n = len(ins.items_for(mode))
    return _reply(db, scr, TEXT["greeting"][lang].format(n=n), YES_NO[lang])


def handle(db: Session, scr: Screening, text: str, choice: str | None = None, use_llm: bool = True) -> dict:
    lang = scr.language
    if choice is not None and not text:
        # Store what the person actually picked ("कुछ दिन" / "Yes"), not the internal value ("1" / "yes").
        if choice in ("0", "1", "2", "3"):
            user_text = ins.SCALE[lang][int(choice)]
        else:
            user_text = next((o["label"] for o in YES_NO[lang] if o["value"] == choice), choice)
    else:
        user_text = (text or "").strip()
    items = ins.items_for(scr.mode)
    current = items[scr.current_index] if scr.current_index < len(items) else None
    _log(db, scr, "user", user_text, current["id"] if scr.status == "active" and current else None)

    if scr.status in ("done", "declined"):
        return _reply(db, scr, TEXT["finished"][lang])

    if scr.status == "consent":
        from .rules import is_no, is_yes
        if choice == "yes" or (choice is None and is_yes(user_text)):
            scr.status = "active"
            return _ask(db, scr)
        if choice == "no" or (choice is None and is_no(user_text)):
            scr.status = "declined"
            scr.completed_at = utcnow()
            return _reply(db, scr, TEXT["declined"][lang])
        return _reply(db, scr, TEXT["consent_again"][lang], YES_NO[lang])

    item = current
    if choice is not None and choice in ("0", "1", "2", "3"):
        res = {"score": int(choice), "confidence": 1.0, "intent": "answer", "risk": False, "method": "button"}
    else:
        res = llm.interpret(item, user_text, use_llm=use_llm)

    # Safety: keyword/LLM flag, or any non-zero answer to PHQ-9 item 9.
    risk = res["risk"] or (item["id"] == "PHQ9_9" and res["score"] is not None and res["score"] >= 1)
    prefix = ""
    if risk:
        scr.flagged = True
        prefix = TEXT["safety"][lang] + "\n\n"

    if res["intent"] == "question" and res["score"] is None:
        ans = rag.answer(user_text, lang)
        return _ask(db, scr, prefix=prefix + ans["answer"] + "\n\n", risk=risk, sources=ans["sources"])

    if res["score"] is None or res["confidence"] < CONFIDENCE_THRESHOLD:
        scr.clarify_count += 1
        msg = TEXT["clarify_buttons" if scr.clarify_count > MAX_CLARIFY else "clarify"][lang]
        return _reply(db, scr, prefix + msg, _scale_options(lang), risk=risk)

    db.add(Response(screening_id=scr.id, item_id=item["id"], score=res["score"], confidence=res["confidence"],
                    method=res["method"], answer_text=user_text, risk=risk))
    scr.current_index += 1
    scr.clarify_count = 0

    if scr.current_index >= len(items):
        return _finish(db, scr, prefix, risk)

    nxt = items[scr.current_index]
    if nxt["inst"] != item["inst"]:
        prefix += TEXT["to_gad"][lang] + " "
    return _ask(db, scr, prefix=prefix, risk=risk)


def state(db: Session, scr: Screening) -> dict:
    """Everything the app needs to redraw a check-in after a page refresh (read-only, logs nothing)."""
    lang, items = scr.language, ins.items_for(scr.mode)
    active = scr.status == "active" and scr.current_index < len(items)
    result = None
    if scr.status == "done":
        scores = {r.item_id: r.score for r in db.query(Response).filter(Response.screening_id == scr.id)}
        result = {**ins.summarise(scr.mode, scores), "flagged": scr.flagged}
    turns = db.query(Turn).filter(Turn.screening_id == scr.id).order_by(Turn.id).all()
    return {
        "screening_id": scr.id, "language": lang, "mode": scr.mode, "status": scr.status,
        "options": YES_NO[lang] if scr.status == "consent" else _scale_options(lang) if active else [],
        "progress": {"current": min(scr.current_index, len(items)), "total": len(items)},
        "flagged": scr.flagged, "result": result, "item_id": items[scr.current_index]["id"] if active else None,
        "turns": [{"role": t.role, "text": t.text} for t in turns],
    }


def _ask(db: Session, scr: Screening, prefix: str = "", risk: bool = False, sources=None) -> dict:
    item = ins.items_for(scr.mode)[scr.current_index]
    return _reply(db, scr, prefix + ins.question_text(item, scr.language), _scale_options(scr.language),
                  risk=risk, sources=sources)


def _finish(db: Session, scr: Screening, prefix: str, risk: bool) -> dict:
    lang = scr.language
    db.flush()
    scores = {r.item_id: r.score for r in db.query(Response).filter(Response.screening_id == scr.id)}
    summary = ins.summarise(scr.mode, scores)
    scr.phq_total = summary["depression"]["total"]
    scr.gad_total = summary["anxiety"]["total"]
    scr.status = "done"
    scr.completed_at = utcnow()

    def sev(s):
        return ins.SEVERITY_HI.get(s, s) if lang == "hi" else s

    d, a = summary["depression"], summary["anxiety"]
    msg = TEXT["result"][lang].format(d_inst=d["instrument"], d_total=d["total"], d_max=d["max"], d_sev=sev(d["severity"]),
                                      a_inst=a["instrument"], a_total=a["total"], a_max=a["max"], a_sev=sev(a["severity"]))
    msg += TEXT["advise"][lang] if (d["positive"] or a["positive"] or scr.flagged) else TEXT["fine"][lang]
    summary["flagged"] = scr.flagged
    return _reply(db, scr, prefix + msg, risk=risk, result=summary)
