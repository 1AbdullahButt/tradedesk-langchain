"""
app.py  (stretch goal)
------
A small chat website for TradeDesk, made with Streamlit.
Left side: chat with the desk.  Right side (sidebar): the staff view
(intent, route, lead score and the full ticket JSON) for the last message.

Run it with:  streamlit run app.py
"""

import json
from pathlib import Path

import streamlit as st

from chains import desk_chain
from main import DEMO_MESSAGES

st.set_page_config(page_title="TradeDesk", page_icon="🔧", layout="wide")

# st.session_state keeps values between clicks. We store the chat as a plain Python list.
if "chat" not in st.session_state:
    st.session_state.chat = []          # list of {"role": "user"/"assistant", "text": ...}
if "last_ticket" not in st.session_state:
    st.session_state.last_ticket = None

st.title("🔧 TradeDesk")
st.caption("AI inbound desk for Northbridge Plumbing & Heating (fictional company, example prices and policies).")

# ---- Sidebar: example messages + staff view ----
with st.sidebar:
    st.header("Try an example")
    example = st.selectbox("Demo messages", [""] + DEMO_MESSAGES, format_func=lambda text: text[:70] or "(choose one)")
    send_example = st.button("Send this example", disabled=(example == ""))

    st.divider()
    st.header("Staff view (last message)")
    ticket = st.session_state.last_ticket
    if ticket is None:
        st.info("Send a message to see the ticket here.")
    else:
        st.write("**Intent:**", ticket["intent"])
        st.write("**Route:**", ticket["route"])
        st.write("**Lead score:**", ticket["lead_score"])
        st.write("**Priority:**", ticket["priority"])
        if ticket["human_review_needed"]:
            st.warning("Human review needed")
        st.write("**Next action:**", ticket["next_action"])
        if "lead_reasons" in ticket:
            st.write("**Lead score reasons:**")
            for reason in ticket["lead_reasons"]:
                st.write("-", reason)
        st.write("**Ticket JSON**")
        st.json(ticket)

    st.divider()
    saved_file = Path(__file__).parent / "demo_tickets.json"
    if saved_file.exists():
        with st.expander("Saved demo run (no API calls)"):
            st.json(json.loads(saved_file.read_text(encoding="utf-8")), expanded=False)

# ---- Show the chat so far ----
for turn in st.session_state.chat:
    with st.chat_message(turn["role"]):
        st.write(turn["text"])

# ---- Get a new message (typed, or the example button) ----
typed = st.chat_input("Type a customer message...")
new_message = typed
if send_example:
    new_message = example

if new_message:
    st.session_state.chat.append({"role": "user", "text": new_message})
    with st.spinner("TradeDesk is thinking..."):
        result = desk_chain.invoke(new_message)
    st.session_state.chat.append({"role": "assistant", "text": result["customer_reply"]})
    st.session_state.last_ticket = result["staff_ticket"]
    st.rerun()   # redraw the page so the new messages and ticket appear
