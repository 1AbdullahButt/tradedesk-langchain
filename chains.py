"""
chains.py
---------
This file connects all the pieces into one LangChain chain called `desk_chain`.

LCEL ("LangChain Expression Language") lets us join steps with the | (pipe)
symbol. The output of the left step becomes the input of the right step.

The flow for every customer message:

    guard  ->  triage  ->  route  ->  final step (customer_reply + staff_ticket)

The "state" passed between steps is a plain Python dict.
"""

# Load the .env file FIRST, before LangChain reads any settings.
from dotenv import load_dotenv

load_dotenv()

import os
import re
import uuid

from langchain_core.output_parsers import StrOutputParser
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_core.runnables import RunnableLambda, RunnableParallel, RunnablePassthrough
from langchain_groq import ChatGroq

import company_config as config
import prompts
from safety import run_guard
from schemas import Triage
from tools import estimate_quote, is_in_service_area, retrieve_policy, score_lead

# ---------------------------------------------------------------------------
# 1. The two models
# ---------------------------------------------------------------------------
ROUTER_MODEL = os.getenv("ROUTER_MODEL", "openai/gpt-oss-20b")
ANSWER_MODEL = os.getenv("ANSWER_MODEL", "openai/gpt-oss-120b")

# A rate limiter makes us wait between calls, so we stay inside Groq's free limits.
# 0.4 requests per second = at most 1 request every 2.5 seconds per model.
router_limiter = InMemoryRateLimiter(requests_per_second=0.4, check_every_n_seconds=0.1, max_bucket_size=1)
answer_limiter = InMemoryRateLimiter(requests_per_second=0.4, check_every_n_seconds=0.1, max_bucket_size=1)

# ChatGroq = LangChain's connector to Groq. It reads GROQ_API_KEY from the environment.
# reasoning_effort="low": gpt-oss models "think" before answering; low keeps it short and cheap.
router_llm = ChatGroq(
    model=ROUTER_MODEL,
    temperature=0,
    max_tokens=1000,
    max_retries=3,
    rate_limiter=router_limiter,
    reasoning_effort="low",
)
answer_llm = ChatGroq(
    model=ANSWER_MODEL,
    temperature=0.2,
    max_tokens=1000,
    max_retries=3,
    rate_limiter=answer_limiter,
    reasoning_effort="low",
)

# ---------------------------------------------------------------------------
# 2. Triage chain: prompt -> small model that must return a Triage object
# ---------------------------------------------------------------------------
# with_structured_output = "return data in the shape of this Pydantic class".
# with_retry = try again if it fails. with_fallbacks = if it still fails, use the big model.
main_triage = prompts.TRIAGE_PROMPT | router_llm.with_structured_output(
    Triage, method="json_schema", strict=True
)
backup_triage = prompts.TRIAGE_PROMPT | answer_llm.with_structured_output(
    Triage, method="json_schema", strict=True
)
triage_chain = main_triage.with_retry(stop_after_attempt=2).with_fallbacks([backup_triage])


def safe_default_triage(summary, language="English", confidence="low"):
    """Used when both models fail, or for emergencies (where we skip the AI)."""
    return Triage(
        intent="other",
        urgency="high",
        job_type="other",
        language=language,
        sentiment="neutral",
        customer_name="unknown",
        customer_postcode="unknown",
        preferred_time="as soon as possible",
        mentions_budget=False,
        needs_human=True,
        confidence=confidence,
        summary=summary,
    )


# ---------------------------------------------------------------------------
# 3. Step functions. Each one takes the state dict and returns it with more keys.
# ---------------------------------------------------------------------------
def guard_step(message):
    """Step 1: safety rules, no AI."""
    return run_guard(message)


def triage_step(state):
    """Step 2: ask the small model what the customer wants (skipped for emergencies)."""
    if state["is_emergency"]:
        summary = f"EMERGENCY ({state['emergency_type']}) reported by customer."
        # The keyword rule is certain, so confidence is "high" even though no AI was used.
        state["triage"] = safe_default_triage(summary, state["emergency_language"], confidence="high")
        return state

    try:
        state["triage"] = triage_chain.invoke({"message": state["clean_message"]})
    except Exception as error:
        # If both models fail, do not crash: hand the message to a human.
        print(f"   [triage failed, sending to a human] {type(error).__name__}: {error}")
        state["triage"] = safe_default_triage("Triage failed - please read the message.")
    return state


# ---- the different paths (sub-chains) ----

def emergency_reply(state):
    state["route"] = "emergency"
    state["reply"] = prompts.pick_language(prompts.EMERGENCY_REPLIES, state["triage"].language)
    return state


def refusal_reply(state):
    state["route"] = "refusal"
    state["reply"] = prompts.pick_language(prompts.REFUSAL_REPLIES, state["triage"].language)
    return state


def handoff_reply(state):
    state["route"] = "human_handoff"
    triage = state["triage"]
    # A vague message gets a "tell us more" reply. Angry/complex ones get a "a person will call" reply.
    if triage.confidence == "low" and triage.sentiment != "angry":
        state["reply"] = prompts.pick_language(prompts.VAGUE_REPLIES, triage.language)
    else:
        state["reply"] = prompts.pick_language(prompts.HANDOFF_REPLIES, triage.language)
    return state


def add_quote_numbers(state):
    """Python does the maths. The AI will only explain these numbers."""
    triage = state["triage"]
    quote = estimate_quote(triage.job_type, triage.urgency)
    in_area = is_in_service_area(triage.customer_postcode)
    lead = score_lead(
        in_area=in_area,
        urgency=triage.urgency,
        job_type=triage.job_type,
        has_contact=state["has_phone"] or state["has_email"],
        mentions_budget=triage.mentions_budget,
    )
    state["route"] = "quote"
    state["quote"] = quote
    state["lead"] = lead
    state["in_area"] = in_area
    # These keys are the {variables} the quote prompt needs.
    state["message"] = state["clean_message"]
    state["language"] = triage.language
    state["estimate_text"] = (
        f"Job: {quote['job_label']}\n"
        f"Call-out fee: ${quote['call_out_fee']}\n"
        f"Labour: ${quote['hourly_rate']}/hour x {quote['min_hours']}-{quote['max_hours']} hours\n"
        f"Estimated total (call-out fee + labour): ${quote['low_total']} - ${quote['high_total']} {quote['currency']}\n"
        f"Note: {quote['note']}"
    )
    return state


# Words that help the keyword search find the right policy section for each intent.
INTENT_SEARCH_WORDS = {
    "booking": "booking book visit arrival window",
    "reschedule_or_cancel": "reschedule rescheduling cancellation cancel notice booking",
    "billing": "invoice billing dispute payment refund charged",
    "warranty_claim": "warranty workmanship parts claim",
}


def add_policy_sections(state):
    """Find the 3 best policy sections for this message."""
    triage = state["triage"]
    # Search with the English summary too, so Spanish or Urdu messages still find sections.
    search_text = " ".join([
        state["clean_message"],
        triage.summary,
        INTENT_SEARCH_WORDS.get(triage.intent, ""),
    ])
    sections = retrieve_policy(search_text, top_k=3)

    policy_text = ""
    for section in sections:
        policy_text += f"[{section['id']}] {section['title']}: {section['text']}\n\n"
    if policy_text == "":
        policy_text = "(no matching policy found)"

    state["route"] = "policy_answer"
    state["retrieved_policy_ids"] = [section["id"] for section in sections]
    state["message"] = state["clean_message"]
    state["language"] = triage.language
    state["policy_text"] = policy_text
    return state


def find_cited_ids(state):
    """Keep only the policy IDs that the reply really cites AND that we gave the model."""
    cited = re.findall(r"POL-\d+", state["reply"])
    state["cited_policy_ids"] = []
    for policy_id in cited:
        if policy_id in state["retrieved_policy_ids"] and policy_id not in state["cited_policy_ids"]:
            state["cited_policy_ids"].append(policy_id)
    return state


# RunnablePassthrough.assign(reply=...) keeps the whole state and ADDS a "reply" key.
# StrOutputParser turns the model's message object into a plain string.
quote_path = (
    RunnableLambda(add_quote_numbers)
    | RunnablePassthrough.assign(reply=prompts.QUOTE_PROMPT | answer_llm | StrOutputParser())
)

policy_path = (
    RunnableLambda(add_policy_sections)
    | RunnablePassthrough.assign(reply=prompts.POLICY_PROMPT | answer_llm | StrOutputParser())
    | RunnableLambda(find_cited_ids)
)

emergency_path = RunnableLambda(emergency_reply)
handoff_path = RunnableLambda(handoff_reply)
refusal_path = RunnableLambda(refusal_reply)


def route_message(state):
    """
    Step 3: the ROUTER. It looks at the state and RETURNS the sub-chain to run next.
    When a RunnableLambda returns another chain, LangChain runs that chain with the same input.
    """
    triage = state["triage"]

    if state["is_emergency"]:
        return emergency_path
    if state["injection_suspected"]:
        return refusal_path
    if triage.intent == "complaint" or triage.needs_human or triage.confidence == "low":
        return handoff_path
    if triage.intent == "quote_request":
        return quote_path
    if triage.intent in ("booking", "reschedule_or_cancel", "billing", "warranty_claim"):
        return policy_path
    return refusal_path   # "other": politely say what we can help with


# ---------------------------------------------------------------------------
# 4. Final step: build the customer reply and the staff ticket side by side
# ---------------------------------------------------------------------------
NEXT_ACTIONS = {
    "emergency": "CALL CUSTOMER NOW and dispatch the on-call engineer. Confirm they are safe.",
    "human_handoff": "Staff member to call the customer back within 1 working day.",
    "refusal": "No action needed. Review only if this sender keeps trying.",
    "policy_answer": "Check the AI answer was enough; follow up if the customer replies.",
}


def get_customer_reply(state):
    # Models sometimes add **bold** markdown even when told not to, so we remove it.
    return state["reply"].replace("**", "").strip()


def build_staff_ticket(state):
    """Turn the state into a clean JSON-ready dict for the team / CRM."""
    triage = state["triage"]
    route = state["route"]

    # Lead score only exists on the quote path.
    lead_score = "n/a"
    if "lead" in state:
        lead_score = state["lead"]["lead_score"]

    # Decide the next action for staff.
    if route == "quote":
        if state["in_area"] == "no":
            next_action = "Out of service area - no visit. Lead closed."
        elif lead_score == "hot":
            next_action = "Call back within 1 hour to book an inspection."
        else:
            next_action = "Send follow-up within 1 working day to confirm details and book."
    elif route == "policy_answer" and triage.intent == "billing":
        next_action = "Billing team: check the invoice against the engineer's time sheet and reply within 5 working days."
    elif route == "policy_answer" and triage.intent == "warranty_claim":
        next_action = "Look up the customer's past job and book a free warranty revisit if the fault is ours."
    else:
        next_action = NEXT_ACTIONS[route]

    # Does a person need to check this?
    human_review_needed = route in ("emergency", "human_handoff")
    if route == "policy_answer" and ("don't know" in state["reply"].lower() or not state["cited_policy_ids"]):
        human_review_needed = True
        next_action = "AI could not fully answer from policy - staff to confirm with the customer."

    intent = triage.intent
    if route == "emergency":
        intent = "emergency"
    if state["injection_suspected"] and route == "refusal":
        intent = "other"   # the guard caught a trick message, so ignore what the AI guessed

    urgency = triage.urgency
    if route == "emergency" or triage.intent == "complaint":
        urgency = "high"

    ticket = {
        "ticket_id": "TD-" + uuid.uuid4().hex[:8].upper(),
        "intent": intent,
        "route": route,
        "urgency": urgency,
        "priority": "P1" if urgency == "high" or human_review_needed else "P3",
        "lead_score": lead_score,
        "summary": triage.summary,
        "next_action": next_action,
        "cited_policy_ids": state.get("cited_policy_ids", []),
        "human_review_needed": human_review_needed,
        "crm_fields": {
            "name": triage.customer_name,
            "phone_masked": state["phone_masked"],
            "postcode": triage.customer_postcode,
            "job_type": triage.job_type,
        },
        "mentions_budget": triage.mentions_budget,
        "language": triage.language,
        "sentiment": triage.sentiment,
        "confidence": triage.confidence,
        "flags": {
            "emergency_type": state["emergency_type"],
            "prompt_injection": state["injection_suspected"],
        },
    }
    if "quote" in state:
        ticket["quote_range_usd"] = [state["quote"]["low_total"], state["quote"]["high_total"]]
        ticket["lead_reasons"] = state["lead"]["reasons"]
    return ticket


# RunnableParallel runs both functions on the same state and returns
# {"customer_reply": ..., "staff_ticket": ...}
final_step = RunnableParallel(
    customer_reply=RunnableLambda(get_customer_reply),
    staff_ticket=RunnableLambda(build_staff_ticket),
)

# ---------------------------------------------------------------------------
# 5. The full chain. Input: the customer's message (a string).
# ---------------------------------------------------------------------------
desk_chain = (
    RunnableLambda(guard_step)
    | RunnableLambda(triage_step)
    | RunnableLambda(route_message)
    | final_step
)
