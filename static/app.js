// MannSaathi participant app: chat + voice in/out, with free fallbacks (browser speech) when server speech is off.
const $ = (id) => document.getElementById(id);
let sid = null, lang = "hi", mode = "full", caps = {}, busy = false;

const T = {
  hi: {
    lead: "पिछले 2 हफ़्तों में आपका मन और चिंताएँ कैसी रहीं, इस पर एक छोटी, निजी बातचीत। हिंदी या अंग्रेज़ी में बोलें या लिखें। यह जाँच (स्क्रीनिंग) है, निदान नहीं।",
    lang: "भाषा / Language", mode: "जाँच चुनें",
    full: ["पूरी जाँच", "16 सवाल · लगभग 5 मिनट"], quick: ["रोज़ का चेक-इन", "4 सवाल · लगभग 1 मिनट"],
    code: "मेरे पास प्रतिभागी कोड है", start: "शुरू करें",
    placeholder: "अपना जवाब लिखें…", send: "भेजें", starting: "शुरुआत",
    progress: (c, t) => `सवाल ${Math.min(c + 1, t)} / ${t}`, done: "पूरा हुआ",
    listening: "सुन रहे हैं… बोलिए। रुकने पर अपने-आप बंद हो जाएगा।", transcribing: "आपके शब्द लिख रहे हैं…",
    checkSend: "अपने शब्द जाँच लें, ज़रूरत हो तो बदलें, फिर ‘भेजें’ दबाएँ।", micBlocked: "माइक की अनुमति दें (ब्राउज़र के एड्रेस बार में माइक आइकन), या जवाब लिखें।",
    sttFail: "आवाज़ समझ नहीं आई। फिर से बोलें या लिखें।", 
    net: "कनेक्शन में दिक्कत है। फिर से भेजें।", source: "स्रोत",
    resultTitle: "आपका सारांश", resultLead: "यह जाँच है, निदान नहीं।",
    dep: ["मन की उदासी", "डिप्रेशन (PHQ)"], anx: ["चिंता / घबराहट", "एंग्ज़ायटी (GAD)"],
    nextTitle: "आगे क्या करें", nextHigh: "आपके जवाबों से लगता है कि किसी डॉक्टर या काउंसलर से बात करना मददगार होगा। टेली-मानस 14416 पर मुफ़्त, 24x7 बात कर सकते हैं।",
    nextLow: "आपके जवाब कम सीमा में हैं। अपना ख्याल रखें, और जब चाहें फिर से चेक-इन करें।",
    urgentTitle: "आपकी सुरक्षा सबसे ज़रूरी है", urgent: "अगर आपको खुद को नुकसान पहुँचाने के विचार आ रहे हैं, तो अभी टेली-मानस 14416 या 112 पर कॉल करें।",
    resumed: "आप वहीं से जारी रख रहे हैं जहाँ आपने छोड़ा था।", startOver: "नए सिरे से शुरू करें",
    again: "फिर से शुरू करें", score: (s, m) => `स्कोर ${s} / ${m}`,
    helpline: 'अभी असुरक्षित महसूस कर रहे हैं? <a href="tel:14416">टेली-मानस 14416</a> (मुफ़्त, 24x7) या <a href="tel:112">112</a> पर कॉल करें।',
    levels: { minimal: "बहुत कम", mild: "हल्का", moderate: "मध्यम", "moderately severe": "काफ़ी ज़्यादा", severe: "गंभीर", "screen positive": "ध्यान देने लायक", "screen negative": "सामान्य" },
  },
  en: {
    lead: "A short, private check-in about your mood and worries over the last 2 weeks. Speak or type in Hindi or English. This is a screening, not a diagnosis.",
    lang: "Language / भाषा", mode: "Choose a check-up",
    full: ["Full check-up", "16 questions · about 5 minutes"], quick: ["Daily check-in", "4 questions · about 1 minute"],
    code: "I have a participant code", start: "Start check-in",
    placeholder: "Type your answer…", send: "Send", starting: "Getting started",
    progress: (c, t) => `Question ${Math.min(c + 1, t)} of ${t}`, done: "Finished",
    listening: "Listening… speak now. It stops by itself when you pause.", transcribing: "Writing down your words…",
    checkSend: "Check your words, edit if needed, then press Send.", micBlocked: "Allow microphone access (mic icon in the address bar), or type your answer.",
    sttFail: "Couldn't catch that. Try again or type your answer.", 
    net: "Connection problem. Please send again.", source: "Source",
    resultTitle: "Your summary", resultLead: "This is a screening, not a diagnosis.",
    dep: ["Low mood", "Depression (PHQ)"], anx: ["Worry and anxiety", "Anxiety (GAD)"],
    nextTitle: "What to do next", nextHigh: "Your answers suggest it would help to talk to a doctor or counsellor. You can call Tele-MANAS on 14416, free, 24x7.",
    nextLow: "Your answers are in the low range. Take care of yourself, and check in again any time.",
    urgentTitle: "Your safety comes first", urgent: "If you are having thoughts of hurting yourself, please call Tele-MANAS on 14416 or 112 right now.",
    resumed: "Welcome back. You're continuing where you left off.", startOver: "Start over",
    again: "Start again", score: (s, m) => `score ${s} of ${m}`,
    helpline: 'Feeling unsafe right now? Call <a href="tel:14416">Tele-MANAS 14416</a> (free, 24x7) or <a href="tel:112">112</a>.',
    levels: { minimal: "Minimal", mild: "Mild", moderate: "Moderate", "moderately severe": "Moderately severe", severe: "Severe", "screen positive": "Worth a closer look", "screen negative": "In the normal range" },
  },
};

// ---------------------------------------------------------------- start screen
function applyLanguage() {
  const t = T[lang];
  $("lead").textContent = t.lead;
  $("langLabel").textContent = t.lang;
  $("modeLabel").textContent = t.mode;
  for (const m of ["full", "quick"]) {
    const b = document.querySelector(`[data-mode="${m}"]`);
    b.querySelector("strong").textContent = t[m][0];
    b.querySelector("span").textContent = t[m][1];
  }
  document.querySelector("details.code summary").textContent = t.code;
  $("startBtn").textContent = t.start;
  $("text").placeholder = t.placeholder;
  document.querySelector(".send").textContent = t.send;
  $("restart").textContent = t.startOver;
  $("helpline").innerHTML = t.helpline;
  document.documentElement.lang = lang;
}

function pick(attr, value) {
  document.querySelectorAll(`[data-${attr}]`).forEach((b) => b.setAttribute("aria-pressed", String(b.dataset[attr] === value)));
}
document.querySelectorAll("[data-lang]").forEach((b) => (b.onclick = () => { lang = b.dataset.lang; pick("lang", lang); applyLanguage(); }));
document.querySelectorAll("[data-mode]").forEach((b) => (b.onclick = () => { mode = b.dataset.mode; pick("mode", mode); }));
applyLanguage();

// ---------------------------------------------------------------- continue after a page refresh
const KEY = "mannsaathi-checkin";
$("restart").onclick = () => { sessionStorage.removeItem(KEY); location.reload(); };

async function resume() {
  const saved = sessionStorage.getItem(KEY);
  if (!saved) return;
  try {
    const r = await fetch(`/api/screenings/${encodeURIComponent(saved)}`);
    if (!r.ok) throw new Error();
    const st = await r.json();
    if (st.status === "done" || st.status === "declined") throw new Error();
    sid = st.screening_id; lang = st.language; mode = st.mode;
    pick("lang", lang); pick("mode", mode); applyLanguage();
    $("setup").classList.add("hidden");
    $("chat").classList.remove("hidden");
    for (const t of st.turns) addMsg(t.role, clean(t.text));
    const note = document.createElement("div");
    note.className = "resume-note";
    note.textContent = T[lang].resumed;
    $("log").appendChild(note);
    $("log").scrollTop = $("log").scrollHeight;
    showState(st);
  } catch (_) {
    sessionStorage.removeItem(KEY); // finished, deleted or unknown: start fresh
  }
}

fetch("/api/health").then((r) => r.json()).then((h) => {
  caps = h;
  const browserStt = "webkitSpeechRecognition" in window || "SpeechRecognition" in window;
  if (!h.stt && !browserStt) $("mic").classList.add("hidden");
}).catch(() => {});

$("startBtn").onclick = async () => {
  $("startBtn").disabled = true;
  try {
    const res = await api("/api/screenings", { language: lang, mode, participant_code: $("pcode").value });
    sid = res.screening_id;
    sessionStorage.setItem(KEY, sid); // this tab only: a shared phone forgets it when the tab is closed
    $("setup").classList.add("hidden");
    $("chat").classList.remove("hidden");
    render(res);
  } catch (_) {
    $("startBtn").disabled = false;
    alertLine(T[lang].net);
  }
};

$("speak").onclick = () => {
  const on = $("speak").getAttribute("aria-pressed") !== "true";
  $("speak").setAttribute("aria-pressed", String(on));
  $("speak").textContent = on ? "🔊" : "🔇";
  if (!on) { if (audio) audio.pause(); speechSynthesis.cancel(); }
};

// ---------------------------------------------------------------- conversation
$("form").onsubmit = (e) => {
  e.preventDefault();
  const t = $("text").value.trim();
  if (t) send({ text: t }, t);
};

async function send(body, shown) {
  if (busy || !sid) return;
  busy = true;
  addMsg("user", shown);
  $("text").value = "";
  $("options").innerHTML = "";
  try {
    render(await api(`/api/screenings/${sid}/messages`, body));
  } catch (_) {
    alertLine(T[lang].net);
  } finally {
    busy = false;
  }
}

const clean = (text) => text.replace(/\s*\[\d+\]/g, "").trim();
// "Treatment, self-care and support › Self-care for sleep / neend ke liye / नींद के लिए" -> "Self-care for sleep"
// Headings look like "Self-care for sleep / neend ke liye / नींद के लिए": show the part in the participant's script.
const prettyFile = (f) => f.replace(/\.(pdf|md|txt)$/i, "").replace(/[_-]+/g, " ");
const sourceName = (title) => {
  const [doc, section = ""] = title.split("›").map((x) => x.trim());
  if (/^part \d+$/i.test(section)) return prettyFile(doc); // uploaded PDF/txt: name the document
  const parts = (section || doc).split(" / ").map((x) => x.trim());
  const hindi = parts.find((x) => /[\u0900-\u097F]/.test(x));
  return lang === "hi" && hindi ? hindi : parts[0];
};

function render(res) {
  addMsg("agent", clean(res.reply), res.risk, res.sources);
  speak(clean(res.reply));
  showState(res);
}

function showState(res) {
  const t = T[lang], p = res.progress;
  const finished = res.status === "done" || res.status === "declined";
  $("progressText").textContent = finished ? t.done : res.status === "consent" ? t.starting : t.progress(p.current, p.total);
  $("bar").style.width = `${finished ? 100 : (100 * p.current) / p.total}%`;
  $("options").innerHTML = "";
  for (const o of res.options) {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = o.label;
    b.onclick = () => send({ choice: o.value }, o.label);
    $("options").appendChild(b);
  }
  if (finished) {
    sessionStorage.removeItem(KEY);
    $("form").classList.add("hidden");
    if (res.result) showResult(res.result);
  }
}

function showResult(r) {
  const t = T[lang];
  const row = (d, [name, what]) => `<div class="score-row">
      <div><div class="name">${name}</div><div class="what">${what} · ${t.score(d.total, d.max)}</div></div>
      <span class="level ${d.positive ? "high" : ""}">${t.levels[d.severity] || d.severity}</span></div>`;
  const high = r.depression.positive || r.anxiety.positive;
  $("result").innerHTML = `<h2>${t.resultTitle}</h2><p class="lead">${t.resultLead}</p>
    ${row(r.depression, t.dep)}${row(r.anxiety, t.anx)}
    ${r.flagged ? `<div class="next urgent"><h3>${t.urgentTitle}</h3><p>${t.urgent}</p></div>` : ""}
    <div class="next"><h3>${t.nextTitle}</h3><p>${high || r.flagged ? t.nextHigh : t.nextLow}</p></div>
    <button class="btn" onclick="location.reload()">${t.again}</button>`;
  $("result").classList.remove("hidden");
  $("chat").classList.add("hidden");
}

function addMsg(role, text, risk = false, sources = []) {
  const div = document.createElement("div");
  div.className = `msg ${role}${risk && role === "agent" ? " risk" : ""}`;
  div.textContent = text;
  if (sources && sources.length) {
    const s = document.createElement("span");
    s.className = "source";
    s.textContent = `${T[lang].source}: ${[...new Set(sources.map((x) => sourceName(x.title)))].join(", ")}`;
    div.appendChild(s);
  }
  $("log").appendChild(div);
  $("log").scrollTop = $("log").scrollHeight;
}

function alertLine(text) { $("micStatus").textContent = text; }

async function api(url, body) {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

// ---------------------------------------------------------------- voice out
let audio = null;
async function speak(text) {
  if ($("speak").getAttribute("aria-pressed") !== "true") return;
  if (audio) audio.pause();
  speechSynthesis.cancel();
  if (caps.tts) {
    try {
      const r = await fetch(`/api/tts?lang=${lang}&text=${encodeURIComponent(text.slice(0, 1500))}`);
      if (r.ok) {
        audio = new Audio(URL.createObjectURL(await r.blob()));
        await audio.play();
        return;
      }
    } catch (_) { /* fall back to the browser voice */ }
  }
  const u = new SpeechSynthesisUtterance(text);
  u.lang = lang === "hi" ? "hi-IN" : "en-IN";
  speechSynthesis.speak(u);
}

// ---------------------------------------------------------------- voice in
// While you speak, the browser's recogniser shows a live transcript in the text box. Recording stops by itself after a
// short pause. Then the server's Whisper model (more accurate, handles Hinglish) replaces the preview, and the person
// checks the words and presses Send.
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
const SILENCE_MS = 1500, MAX_MS = 30000;
let rec = null; // {recorder, stream, recog, ctx, timer, stopped}

$("mic").onclick = () => (rec ? stopRec() : startRec());

function setListening(on) {
  $("mic").classList.toggle("rec", on);
  $("mic").setAttribute("aria-label", on ? "Stop recording" : "Speak your answer");
  $("text").readOnly = on;
}

async function startRec() {
  const t = T[lang];
  if (busy) return;
  if (audio) audio.pause();
  speechSynthesis.cancel();
  $("text").value = "";
  rec = { stopped: false };

  // 1. live preview (Chrome / Edge)
  if (SR) {
    const r = new SR();
    r.lang = lang === "hi" ? "hi-IN" : "en-IN";
    r.interimResults = true;
    r.continuous = true;
    r.onresult = (e) => {
      let text = "";
      for (let i = 0; i < e.results.length; i++) text += e.results[i][0].transcript;
      $("text").value = text;
    };
    r.onerror = () => {};
    try { r.start(); rec.recog = r; } catch (_) { /* preview is optional */ }
  }

  // 2. recording for Whisper + silence detection
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    rec.stream = stream;
    if (caps.stt) {
      const chunks = [];
      rec.recorder = new MediaRecorder(stream);
      rec.recorder.ondataavailable = (e) => chunks.push(e.data);
      rec.recorder.onstop = () => transcribe(new Blob(chunks, { type: rec?.recorder?.mimeType || "audio/webm" }));
      rec.recorder.start();
    }
    watchSilence(stream);
  } catch (_) {
    if (!rec.recog) { rec = null; alertLine(t.micBlocked); return; }
  }
  setListening(true);
  alertLine(t.listening);
  rec.timer = setTimeout(stopRec, MAX_MS);
}

function watchSilence(stream) {
  const ctx = new (window.AudioContext || window.webkitAudioContext)();
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 1024;
  ctx.createMediaStreamSource(stream).connect(analyser);
  rec.ctx = ctx;
  const buf = new Uint8Array(analyser.fftSize);
  let heard = false, quietSince = performance.now();
  const tick = () => {
    if (!rec || rec.stopped) return;
    analyser.getByteTimeDomainData(buf);
    let peak = 0;
    for (const v of buf) peak = Math.max(peak, Math.abs(v - 128));
    const now = performance.now();
    if (peak > 12) { heard = true; quietSince = now; }
    else if (heard && now - quietSince > SILENCE_MS) { stopRec(); return; }
    requestAnimationFrame(tick);
  };
  tick();
}

function stopRec() {
  if (!rec || rec.stopped) return;
  rec.stopped = true;
  clearTimeout(rec.timer);
  setListening(false);
  try { rec.recog && rec.recog.stop(); } catch (_) {}
  try { rec.ctx && rec.ctx.close(); } catch (_) {}
  if (rec.recorder && rec.recorder.state !== "inactive") {
    alertLine(T[lang].transcribing);
    rec.recorder.stop(); // -> transcribe()
  } else {
    finishRec();
  }
}

async function transcribe(blob) {
  const t = T[lang];
  const preview = $("text").value;
  try {
    const fd = new FormData();
    fd.append("audio", blob, "answer.webm");
    const r = await fetch("/api/stt", { method: "POST", body: fd });
    if (!r.ok) throw new Error();
    const { text } = await r.json();
    if (text) $("text").value = text;
  } catch (_) {
    if (!preview) alertLine(t.sttFail);
  }
  finishRec();
}

function finishRec() {
  const t = T[lang];
  if (rec && rec.stream) rec.stream.getTracks().forEach((tr) => tr.stop());
  rec = null;
  if ($("text").value.trim()) {
    alertLine(t.checkSend);
    $("text").focus();
  } else {
    alertLine(t.sttFail);
  }
}

resume();
