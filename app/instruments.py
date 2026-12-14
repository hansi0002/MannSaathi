"""PHQ-9 and GAD-7 items, response scale, scoring and severity bands.

Scoring is deterministic code, never the LLM: the LLM only maps a free-text answer onto 0-3.

NOTE: the Hindi wordings below are working translations written for this prototype.
For any real study, replace them with the officially validated Hindi versions.
"""

SCALE = {
    "en": ["Not at all", "Several days", "More than half the days", "Nearly every day"],
    "hi": ["बिल्कुल नहीं", "कुछ दिन", "आधे से ज़्यादा दिन", "लगभग हर दिन"],
}

ITEMS = [
    # PHQ-9 (depression)
    {"id": "PHQ9_1", "inst": "PHQ9", "en": "little interest or pleasure in doing things",
     "hi": "काम करने में कम रुचि या मज़ा न आना"},
    {"id": "PHQ9_2", "inst": "PHQ9", "en": "feeling down, depressed, or hopeless",
     "hi": "उदास, निराश या मायूस महसूस करना"},
    {"id": "PHQ9_3", "inst": "PHQ9", "en": "trouble falling or staying asleep, or sleeping too much",
     "hi": "नींद आने या सोते रहने में परेशानी, या बहुत ज़्यादा सोना"},
    {"id": "PHQ9_4", "inst": "PHQ9", "en": "feeling tired or having little energy",
     "hi": "थकान महसूस करना या ऊर्जा की कमी"},
    {"id": "PHQ9_5", "inst": "PHQ9", "en": "poor appetite or overeating",
     "hi": "भूख कम लगना या ज़रूरत से ज़्यादा खाना"},
    {"id": "PHQ9_6", "inst": "PHQ9",
     "en": "feeling bad about yourself, or that you are a failure or have let yourself or your family down",
     "hi": "अपने बारे में बुरा महसूस करना, या यह लगना कि आप असफल हैं या आपने खुद को या परिवार को निराश किया है"},
    {"id": "PHQ9_7", "inst": "PHQ9",
     "en": "trouble concentrating on things, such as reading the newspaper or watching television",
     "hi": "चीज़ों पर ध्यान लगाने में परेशानी, जैसे अख़बार पढ़ना या टीवी देखना"},
    {"id": "PHQ9_8", "inst": "PHQ9",
     "en": "moving or speaking so slowly that other people could have noticed, or the opposite: "
           "being so fidgety or restless that you have been moving around a lot more than usual",
     "hi": "इतना धीरे चलना या बोलना कि दूसरों ने ध्यान दिया हो, या इसका उल्टा: "
           "इतनी बेचैनी कि आप सामान्य से बहुत ज़्यादा इधर-उधर घूमते रहे हों"},
    {"id": "PHQ9_9", "inst": "PHQ9",
     "en": "thoughts that you would be better off dead, or of hurting yourself in some way",
     "hi": "यह विचार आना कि आपके लिए मर जाना बेहतर होगा, या खुद को किसी तरह नुकसान पहुँचाने के विचार"},
    # GAD-7 (anxiety)
    {"id": "GAD7_1", "inst": "GAD7", "en": "feeling nervous, anxious, or on edge",
     "hi": "घबराहट, चिंता या बेचैनी महसूस करना"},
    {"id": "GAD7_2", "inst": "GAD7", "en": "not being able to stop or control worrying",
     "hi": "चिंता को रोक न पाना या उस पर काबू न कर पाना"},
    {"id": "GAD7_3", "inst": "GAD7", "en": "worrying too much about different things",
     "hi": "अलग-अलग बातों को लेकर बहुत ज़्यादा चिंता करना"},
    {"id": "GAD7_4", "inst": "GAD7", "en": "trouble relaxing", "hi": "आराम करने में परेशानी"},
    {"id": "GAD7_5", "inst": "GAD7", "en": "being so restless that it is hard to sit still",
     "hi": "इतनी बेचैनी कि एक जगह बैठना मुश्किल हो"},
    {"id": "GAD7_6", "inst": "GAD7", "en": "becoming easily annoyed or irritable",
     "hi": "जल्दी चिढ़ जाना या गुस्सा आ जाना"},
    {"id": "GAD7_7", "inst": "GAD7", "en": "feeling afraid, as if something awful might happen",
     "hi": "डर लगना, जैसे कुछ बहुत बुरा होने वाला है"},
]
ITEM_BY_ID = {it["id"]: it for it in ITEMS}

# PHQ-2 / GAD-2 are the first two items of each scale: used for short repeated (EMA-style) check-ins.
QUICK_IDS = ["PHQ9_1", "PHQ9_2", "GAD7_1", "GAD7_2"]


def items_for(mode: str) -> list[dict]:
    if mode == "quick":
        return [ITEM_BY_ID[i] for i in QUICK_IDS]
    return ITEMS


STEM = {
    "en": "Over the last 2 weeks, how often have you been bothered by {item}?",
    "hi": "पिछले 2 हफ़्तों में, आपको कितनी बार इस बात से परेशानी हुई: {item}?",
}


def question_text(item: dict, lang: str) -> str:
    return STEM[lang].format(item=item[lang])


PHQ9_BANDS = [(4, "minimal"), (9, "mild"), (14, "moderate"), (19, "moderately severe"), (27, "severe")]
GAD7_BANDS = [(4, "minimal"), (9, "mild"), (14, "moderate"), (21, "severe")]
SEVERITY_HI = {"minimal": "न्यूनतम", "mild": "हल्का", "moderate": "मध्यम",
               "moderately severe": "मध्यम-गंभीर", "severe": "गंभीर",
               "screen positive": "आगे जाँच की सलाह", "screen negative": "सामान्य सीमा में"}


def band(total: int, bands) -> str:
    for upper, label in bands:
        if total <= upper:
            return label
    return bands[-1][1]


def summarise(mode: str, scores: dict[str, int]) -> dict:
    """scores: item_id -> 0..3. Returns totals, severity and screen result per domain."""
    phq = sum(v for k, v in scores.items() if k.startswith("PHQ9"))
    gad = sum(v for k, v in scores.items() if k.startswith("GAD7"))
    if mode == "quick":
        # PHQ-2 >= 3 and GAD-2 >= 3 are the standard cut-offs for a positive screen.
        return {
            "depression": {"instrument": "PHQ-2", "total": phq, "max": 6, "positive": phq >= 3,
                           "severity": "screen positive" if phq >= 3 else "screen negative"},
            "anxiety": {"instrument": "GAD-2", "total": gad, "max": 6, "positive": gad >= 3,
                        "severity": "screen positive" if gad >= 3 else "screen negative"},
        }
    return {
        "depression": {"instrument": "PHQ-9", "total": phq, "max": 27, "positive": phq >= 10,
                       "severity": band(phq, PHQ9_BANDS)},
        "anxiety": {"instrument": "GAD-7", "total": gad, "max": 21, "positive": gad >= 10,
                    "severity": band(gad, GAD7_BANDS)},
    }
