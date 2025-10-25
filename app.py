import os, json, sqlite3, re
from datetime import datetime, timedelta
import streamlit as st
from groq import Groq
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
import pandas as pd

# --- Groq API setup ---
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
groq_client = Groq(api_key=GROQ_API_KEY) if GROQ_API_KEY else None
AI_CONNECTED = groq_client is not None


# ================== PAGE ==================
st.set_page_config(page_title="CompaniOn+ (Dementia Support)", page_icon="🤍", layout="centered")

# Minimal dark theme + tidy bubbles
st.markdown("""
<style>
.chat-feed { display:flex; flex-direction:column; gap:10px; }
.chat-bubble{
  display:inline-block; max-width:72%; padding:12px 14px;
  border-radius:18px; border:1px solid #334155; line-height:1.35;
  word-wrap:break-word; white-space:pre-wrap; color:#e5e7eb;
}
.bot{ align-self:flex-start; background:#0f2031; border-color:#1f2937; }
.user{ align-self:flex-end; background:#1d3b3c; border-color:#274047; margin-left:auto; }
.bubble-label{ font-weight:700; margin-right:.25rem; color:#f8fafc; }
.card { padding:14px 16px; border-radius:14px; background:#0f2031; color:#e5e7eb; border:1px solid #1f2937; }
.warn { background:#3b1f1f; border-color:#7f1d1d; }
.small { font-size:0.9rem; color:#cbd5e1; }
</style>
""", unsafe_allow_html=True)

# ================== KEYS / CLIENTS ==================
if "GROQ_API_KEY" in st.secrets:
    os.environ["GROQ_API_KEY"] = st.secrets["GROQ_API_KEY"]
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
groq_client = Groq(api_key=GROQ_API_KEY) if GROQ_API_KEY else None
analyzer = SentimentIntensityAnalyzer()

DB_PATH = "companion.db"

# ================== DB HELPERS ==================
def init_db():
    if not os.path.exists("schema.sql"): return
    conn = sqlite3.connect(DB_PATH)
    with open("schema.sql", "r") as f:
        conn.executescript(f.read())
    conn.commit(); conn.close()

def conn():
    return sqlite3.connect(DB_PATH)

def save_fact(user_id, key, value):
    c = conn(); cur = c.cursor()
    cur.execute("""
        INSERT INTO facts (user_id,fact_key,fact_value,created_at)
        VALUES (?,?,?,?)
        ON CONFLICT(user_id,fact_key) DO UPDATE SET fact_value=excluded.fact_value
    """, (user_id, key, value, datetime.utcnow().isoformat()))
    c.commit(); c.close()

def get_facts(user_id):
    c = conn(); cur = c.cursor()
    cur.execute("SELECT fact_key,fact_value FROM facts WHERE user_id=?", (user_id,))
    rows = cur.fetchall(); c.close()
    return {k:v for (k,v) in rows}

def log_message(user_id, role, content):
    c = conn(); cur = c.cursor()
    cur.execute("INSERT INTO messages (user_id,role,content,created_at) VALUES (?,?,?,?)",
                (user_id, role, content, datetime.utcnow().isoformat()))
    c.commit(); c.close()

def get_recent_messages(user_id, limit=30):
    c = conn(); cur = c.cursor()
    cur.execute("""
        SELECT role, content FROM messages
        WHERE user_id=? ORDER BY created_at DESC, id DESC LIMIT ?
    """, (user_id, limit))
    rows = cur.fetchall(); c.close()
    return [{"role": r, "content": t} for (r,t) in rows][::-1]

def log_mood(user_id, score):
    label = "neutral"
    if score <= -0.2: label = "low"
    elif score >= 0.2: label = "high"
    c = conn(); cur = c.cursor()
    cur.execute("INSERT INTO mood_log (user_id,score,label,created_at) VALUES (?,?,?,?)",
                (user_id, score, label, datetime.utcnow().isoformat()))
    c.commit(); c.close()

def get_mood_last_days(user_id, days=7):
    since = (datetime.utcnow() - timedelta(days=days)).isoformat()
    c = conn(); cur = c.cursor()
    cur.execute("""
        SELECT created_at, score FROM mood_log
        WHERE user_id=? AND created_at>=? ORDER BY created_at
    """, (user_id, since))
    rows = cur.fetchall(); c.close()
    return rows

# Reminders
def add_reminder(user_id, text):
    c = conn(); cur = c.cursor()
    cur.execute("INSERT INTO reminders (user_id,text,created_at) VALUES (?,?,?)",
                (user_id, text, datetime.utcnow().isoformat()))
    c.commit(); c.close()

def list_reminders(user_id):
    c = conn(); cur = c.cursor()
    cur.execute("SELECT id, text, created_at FROM reminders WHERE user_id=? ORDER BY id DESC", (user_id,))
    rows = cur.fetchall(); c.close()
    return rows

# Reset demo data
def reset_user_data(user_id):
    c = conn(); cur = c.cursor()
    cur.execute("DELETE FROM messages WHERE user_id=?", (user_id,))
    cur.execute("DELETE FROM mood_log WHERE user_id=?", (user_id,))
    cur.execute("DELETE FROM reminders WHERE user_id=?", (user_id,))
    cur.execute("DELETE FROM facts WHERE user_id=?", (user_id,))
    c.commit(); c.close()
    st.session_state.clear()
    st.success("Demo data erased. Starting fresh!")
    st.rerun()

# ================== INIT ==================
init_db()
if "user_id" not in st.session_state:
    st.session_state.user_id = "demo_user_1"
USER = st.session_state.user_id

# ================== HEADER & RESET ==================
st.title("🤍 CompaniOn+")
st.caption("A gentle, memory-aware companion for people living alone with early-stage dementia.")

with st.sidebar:
    st.markdown("### Demo Controls")
    if st.button("🔄 Reset Demo (erase my data)"):
        reset_user_data(USER)

    st.markdown("---")
    st.markdown("### AI connection")
    if AI_CONNECTED:
        st.success("✅ Groq connected")
        st.caption(f"Key loaded: ****{GROQ_API_KEY[-6:]}")  # tail only
    else:
        st.error("❌ Offline fallback — no key or client")
        st.caption("Ensure `.streamlit/secrets.toml` exists and restart Streamlit.")


facts = get_facts(USER)
name = facts.get("name","").strip() or "friend"
city = (facts.get("city","") or "").strip()
pet = (facts.get("pet","") or "").strip()
hobby = (facts.get("hobby","") or "").strip()
caregiver_name = (facts.get("caregiver_name","") or "").strip()
caregiver_phone = (facts.get("caregiver_phone","") or "").strip()

# Orientation card
now = datetime.now()
nice_time = now.strftime("%A, %b %d • %I:%M %p")
where = f"in {city}" if city else ""
st.markdown(f"""
<div class="card"><b>Hello {name}.</b><br>
Today is {nice_time} {where}.
</div>
""", unsafe_allow_html=True)

# ================== PROFILE ==================
with st.expander("About you (I remember these)", expanded=True):
    col1, col2 = st.columns(2)
    with col1:
        i_name = st.text_input("Your name", value=facts.get("name",""))
        i_city = st.text_input("Your city", value=facts.get("city",""))
        i_pet  = st.text_input("A pet (optional)", value=facts.get("pet",""))
    with col2:
        i_hobby = st.text_input("A hobby you enjoy", value=facts.get("hobby",""))
        i_cg_name = st.text_input("Caregiver name (optional)", value=facts.get("caregiver_name",""))
        i_cg_phone = st.text_input("Caregiver phone (optional)", value=facts.get("caregiver_phone",""))
    if st.button("Save details", type="primary"):
        for k,v in {
            "name":i_name, "city":i_city, "pet":i_pet, "hobby":i_hobby,
            "caregiver_name":i_cg_name, "caregiver_phone":i_cg_phone
        }.items():
            if (v or "").strip():
                save_fact(USER, k, v.strip())
        st.success("Saved. I will remember this next time.")
        facts = get_facts(USER)  # refresh

# ================== PROMPTS & HELPERS ==================
def system_prompt_dementia(name: str, facts: dict) -> str:
    """Short, concrete, dementia-friendly. Ask ONE simple follow-up.
       Only offer ONE tiny action when mood is neutral/low or requested."""
    profile_bits = []
    for k in ["city","pet","hobby","caregiver_name"]:
        if facts.get(k): profile_bits.append(f"{k}:{facts[k]}")
    profile_txt = "; ".join(profile_bits) if profile_bits else "no saved details"
    return f"""
You are CompaniOn+, a warm companion for a person living alone with early-stage dementia.
Write simply: short sentences, one idea at a time. Use {name}'s name gently.
You may mention familiar details sometimes ({profile_txt}) to comfort them.
Always be kind and reassuring. Never give medical or legal advice.
Ask at most ONE easy follow-up question.
If mood is neutral or low, you may suggest ONE tiny, concrete activity they can do now (e.g., take 3 slow breaths, sip water,
look at a favorite photo). If mood is clearly positive, celebrate briefly and skip the suggestion unless they ask for ideas.
"""

def extract_simple_facts(text: str):
    m = re.search(r"\bmy name is ([A-Z][a-z]+)", text, re.I)
    if m: save_fact(USER, "name", m.group(1).strip())
    m = re.search(r"\b(live in|from)\s+([A-Za-z][A-Za-z\s]+)$", text, re.I)
    if m: save_fact(USER, "city", m.group(2).strip())
    m = re.search(r"\b(cat|dog|parrot|bird|pet)\b.*\bnamed\s+([A-Za-z][A-Za-z]+)", text, re.I)
    if m: save_fact(USER, "pet", f"{m.group(1)} named {m.group(2)}")
    m = re.search(r"\b(I (like|love|enjoy)\s+([A-Za-z\s]+))", text, re.I)
    if m: save_fact(USER, "hobby", m.group(3).strip())

def mood_label_from_score(s: float) -> str:
    if s >= 0.55: return "very positive"
    if s >= 0.20: return "positive"
    if s > -0.20: return "neutral"
    if s > -0.55: return "low"
    return "very low"

def summarize_context_for_model(db_recent: list, max_pairs: int = 4) -> str:
    """Tiny, cheap summary to orient the model without big token cost."""
    pairs = []
    turn = []
    for m in db_recent[-max_pairs*2:]:
        role = m["role"]
        txt = m["content"].replace("\n", " ").strip()
        if role == "user":
            if turn: pairs.append(turn); turn = []
            turn = [f"User: {txt}"]
        else:
            if turn:
                turn.append(f"Bot: {txt}")
                pairs.append(turn); turn = []
    if turn: pairs.append(turn)
    flat = []
    for p in pairs[-max_pairs:]:
        flat.append(" / ".join(p))
    return " | ".join(flat) if flat else "None"

# ================== CHAT ==================
st.subheader("Chat")

if "messages" not in st.session_state:
    st.session_state.messages = []

# render chat
st.markdown('<div class="chat-feed">', unsafe_allow_html=True)
for m in st.session_state.messages:
    role = m["role"]
    if role == "assistant":
        st.markdown(f'<div class="chat-bubble bot"><span class="bubble-label">CompaniOn:</span>{m["content"]}</div>', unsafe_allow_html=True)
    else:
        st.markdown(f'<div class="chat-bubble user"><span class="bubble-label">You:</span>{m["content"]}</div>', unsafe_allow_html=True)
st.markdown('</div>', unsafe_allow_html=True)

# input (auto-clears)
user_input = st.chat_input("Tell me how your day is going…")

def crisis_banner():
    who = caregiver_name or "a trusted person"
    phone = f" ({caregiver_phone})" if caregiver_name and caregiver_phone else ""
    st.markdown(f"""
<div class="card warn">
<b>If you are in danger or feel like you might hurt yourself, please call local emergency services.</b><br>
You can also reach out to {who}{phone} for help right now.
</div>
""", unsafe_allow_html=True)

if user_input:
    text = user_input.strip()
    st.session_state.messages.append({"role":"user","content":text})
    log_message(USER, "user", text)
    extract_simple_facts(text)

    # simple safety
    crisis_words = ["suicide","kill myself","hurt myself","want to die","end my life"]
    if any(w in text.lower() for w in crisis_words):
        crisis_banner()

    # mood log + label
    vs = analyzer.polarity_scores(text)
    compound = vs["compound"]
    log_mood(USER, compound)
    label = mood_label_from_score(compound)

    # memory cues
    memory_hint = []
    if pet:   memory_hint.append(f"You have a {pet}.")
    if hobby: memory_hint.append(f"You enjoy {hobby}.")
    if city:  memory_hint.append(f"You live in {city}.")
    memory_txt = " ".join(memory_hint)

    # short context summary for the model
    db_recent = get_recent_messages(USER, limit=12)
    ctx_summary = summarize_context_for_model(db_recent, max_pairs=4)

    # build system + user payload for LLM
    sys = system_prompt_dementia(name, facts)
    asked_for_ideas = any(q in text.lower() for q in ["what should i do", "what do i do", "any ideas", "what now"])

    user_payload = f"""
Current mood (VADER): {label} (compound={compound:+.2f})
Memory cues: {memory_txt or 'None'}
Recent chat summary: {ctx_summary}
User just said: "{text}"

Instructions:
- Answer with 1–2 short sentences, warm and concrete.
- Start by acknowledging the mood and the specific content.
- Ask ONE simple follow-up question at the end.
- Only if mood is neutral/low OR the user asked for ideas, offer ONE tiny action they can do now (no bold, no lists).
- If mood is positive, celebrate briefly and skip the action unless they asked for ideas.
"""

    with st.spinner("CompaniOn is thinking…"):
        reply = f"I’m here with you, {name}. Tell me a little more."
        usage_note = ""
        try:
            if groq_client:
                resp = groq_client.chat.completions.create(
                    model="llama3-8b-8192",
                    temperature=0.7,
                    max_tokens=180,
                    messages=[
                        {"role":"system","content":sys},
                        {"role":"user","content":user_payload}
                    ]
                )
                reply = resp.choices[0].message.content.strip()
                try:
                    usage_note = f"Tokens — prompt:{resp.usage.prompt_tokens} completion:{resp.usage.completion_tokens} total:{resp.usage.total_tokens}"
                except Exception:
                    pass
            else:
                # Offline fallback
                if label in ["neutral","low","very low"] or asked_for_ideas:
                    reply = f"I hear you, {name}. We can take it slow. Would a tiny step help, like taking three slow breaths? What feels doable?"
                else:
                    reply = f"That sounds good, {name}! What part of today felt nicest?"
        except Exception:
            reply = f"I’m here with you, {name}. Tell me a little more."

    st.session_state.messages.append({"role":"assistant","content":reply})
    log_message(USER, "assistant", reply)
    if usage_note: st.caption(usage_note)
    st.rerun()

# ================== WELLNESS TREND ==================
st.subheader("Wellness Trend (last 7 days)")
rows = get_mood_last_days(USER, days=7)
if rows:
    df = pd.DataFrame(rows, columns=["created_at","score"])
    df["created_at"] = pd.to_datetime(df["created_at"])
    df = df.sort_values("created_at")
    st.line_chart(df, x="created_at", y="score", height=160)
    avg7 = df["score"].mean()
    if avg7 >= 0.2:
        st.success(f"Average mood looks positive (avg {avg7:.2f}).")
    elif avg7 <= -0.2:
        st.warning(f"Average mood seems low (avg {avg7:.2f}).")
    else:
        st.info(f"Average mood is neutral (avg {avg7:.2f}).")
else:
    st.caption("No mood data yet — say something in chat to get started.")

# ================== CAREGIVER SUMMARY ==================
st.subheader("Caregiver Summary")
recent_msgs = get_recent_messages(USER, limit=120)
user_msgs = [m["content"].strip() for m in recent_msgs if m["role"] == "user"]

if user_msgs:
    st.markdown("**Recent check-ins (latest first):**")
    for line in user_msgs[::-1][:5]:
        st.markdown(f"- {line}")

    POS, NEG = 0.20, -0.20
    seen = set(); uniq = []
    for t in user_msgs:
        k = t.lower().strip()
        if k and k not in seen:
            seen.add(k); uniq.append(t)

    scored = [{"text": t, "score": analyzer.polarity_scores(t)["compound"]} for t in uniq]
    encouraging = [x for x in scored if x["score"] >= POS]
    concerning  = [x for x in scored if x["score"] <= NEG]

    encouraging = sorted(encouraging, key=lambda x: x["score"], reverse=True)[:3]
    concerning  = sorted(concerning,  key=lambda x: x["score"])[:3]
    conc_set = {c["text"].lower() for c in concerning}
    encouraging = [e for e in encouraging if e["text"].lower() not in conc_set]

    colA, colB = st.columns(2)
    with colA:
        st.markdown("**Most encouraging notes:**")
        if encouraging:
            for e in encouraging:
                st.markdown(f"✅ {e['text']} *(score {e['score']:+.2f})*")
        else:
            st.caption("None detected yet.")
    with colB:
        st.markdown("**Most concerning notes:**")
        if concerning:
            for w in concerning:
                st.markdown(f"⚠️ {w['text']} *(score {w['score']:+.2f})*")
        else:
            st.caption("None detected yet.")

    if st.button("Generate 1-sentence caregiver summary (uses a few tokens)"):
        summary = "Summary unavailable."
        try:
            if groq_client:
                last_8 = user_msgs[-8:]
                prompt = [
                    {"role":"system","content":"In ONE gentle sentence, summarize emotional themes. No advice or diagnosis."},
                    {"role":"user","content":"\n".join(last_8)}
                ]
                resp = groq_client.chat.completions.create(
                    model="llama3-8b-8192",
                    temperature=0.2, max_tokens=60, messages=prompt
                )
                summary = resp.choices[0].message.content.strip()
        except Exception as e:
            summary = f"(AI summary error: {e})"
        st.info(f"**Summary:** {summary}")
else:
    st.caption("No recent messages yet.")

# ================== REMINDERS & GENTLE ACTIVITIES ==================
with st.expander("Reminders"):
    rtext = st.text_input("Add a short reminder (e.g., “take morning pill” or “call Lily”)")
    if st.button("Save reminder"):
        if rtext.strip():
            add_reminder(USER, rtext.strip())
            st.success("Saved.")
    rems = list_reminders(USER)
    if rems:
        st.markdown("**Your reminders:**")
        for (_id, txt, ts) in rems:
            st.markdown(f"- {txt}  <span class='small'>(added {ts[:16]})</span>", unsafe_allow_html=True)
    else:
        st.caption("No reminders yet.")

st.subheader("Gentle activities")
suggestions = []
if hobby: suggestions.append(f"Do a small {hobby} activity for 2 minutes.")
if pet:   suggestions.append(f"Sit with {pet} and notice three things you like about them.")
if city:  suggestions.append(f"Look out the window and name a place you like in {city}.")
suggestions += ["Look at a favorite photo.", "Have a warm drink.", "Take three slow breaths: in 4, hold 4, out 6."]
for s in suggestions[:4]:
    st.markdown(f"• {s}")

st.caption("CompaniOn+ does not give medical advice. If you are in danger, call local emergency services.")
