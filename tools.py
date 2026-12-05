"""
tools.py
--------
Plain Python helpers. No AI here, so the numbers are always exact and repeatable.

- estimate_quote()   -> price range for a job, from company_config.py
- score_lead()       -> hot / warm / cold, from a simple points rubric
- retrieve_policy()  -> the 3 policy sections that best match a question
"""

import re
from pathlib import Path

import company_config as config

POLICY_FILE = Path(__file__).parent / "kb" / "policy.md"

# Common words we ignore when matching a question to policy sections.
STOP_WORDS = {
    "a", "an", "the", "and", "or", "but", "is", "are", "was", "were", "be", "to", "of",
    "in", "on", "at", "for", "with", "my", "me", "i", "you", "your", "we", "our", "it",
    "this", "that", "can", "do", "does", "did", "have", "has", "had", "will", "would",
    "please", "hi", "hello", "thanks", "if", "not", "no", "so", "what", "how", "when",
    "from", "by", "as", "am", "there", "they", "them", "about", "any", "all", "up",
}


# ---------------------------------------------------------------------------
# Service area
# ---------------------------------------------------------------------------
def is_in_service_area(postcode):
    """Return 'yes', 'no' or 'unknown' (if the customer gave no zip code)."""
    found = re.search(r"\b\d{5}\b", str(postcode))
    if not found:
        return "unknown"
    if found.group() in config.SERVICE_AREA_ZIPS:
        return "yes"
    return "no"


# ---------------------------------------------------------------------------
# Quote estimate
# ---------------------------------------------------------------------------
def estimate_quote(job_type, urgency):
    """
    Price range = call-out fee + (hourly rate x hours), for the min and max hours.
    Urgent (high urgency) jobs use the higher same-day hourly rate.
    """
    job = config.JOB_TYPES.get(job_type, config.JOB_TYPES["other"])

    if urgency == "high":
        rate = config.URGENT_HOURLY_RATE
    else:
        rate = config.HOURLY_RATE

    low_total = config.CALL_OUT_FEE + rate * job["min_hours"]
    high_total = config.CALL_OUT_FEE + rate * job["max_hours"]

    return {
        "job_type": job_type,
        "job_label": job["label"],
        "call_out_fee": config.CALL_OUT_FEE,
        "hourly_rate": rate,
        "min_hours": job["min_hours"],
        "max_hours": job["max_hours"],
        "low_total": low_total,
        "high_total": high_total,
        "currency": config.CURRENCY,
        "note": "Labour estimate only. Parts are extra. A fixed quote is given after inspection.",
    }


# ---------------------------------------------------------------------------
# Lead scoring
# ---------------------------------------------------------------------------
def score_lead(in_area, urgency, job_type, has_contact, mentions_budget):
    """
    A simple points rubric. More points = better sales lead.
      in service area: +3   (outside the area = always 'cold')
      urgency high: +2, medium: +1
      job value high: +3, medium: +2, low: +1
      contact details given: +2
      states a budget (an amount or limit): +1
    hot = 7 or more, warm = 4 to 6, cold = 3 or less
    """
    points = 0
    reasons = []

    if in_area == "no":
        return {"lead_score": "cold", "points": 0, "reasons": ["outside service area"]}
    if in_area == "yes":
        points += 3
        reasons.append("in service area (+3)")
    else:
        reasons.append("zip code unknown (+0)")

    if urgency == "high":
        points += 2
        reasons.append("high urgency (+2)")
    elif urgency == "medium":
        points += 1
        reasons.append("medium urgency (+1)")

    job_value = config.JOB_TYPES.get(job_type, config.JOB_TYPES["other"])["job_value"]
    value_points = {"high": 3, "medium": 2, "low": 1}[job_value]
    points += value_points
    reasons.append(f"{job_value} value job (+{value_points})")

    if has_contact:
        points += 2
        reasons.append("contact details given (+2)")

    if mentions_budget:
        points += 1
        reasons.append("states a budget (+1)")

    if points >= 7:
        score = "hot"
    elif points >= 4:
        score = "warm"
    else:
        score = "cold"

    return {"lead_score": score, "points": points, "reasons": reasons}


# ---------------------------------------------------------------------------
# Policy retrieval (simple keyword search, no embeddings)
# ---------------------------------------------------------------------------
def load_policy_sections():
    """Split kb/policy.md into sections. Each section starts with '## [POL-xx] Title'."""
    text = POLICY_FILE.read_text(encoding="utf-8")
    sections = []
    for block in text.split("\n## ")[1:]:          # [1:] skips the file title
        first_line, _, body = block.partition("\n")
        found = re.match(r"\[(POL-\d+)\]\s*(.*)", first_line.strip())
        if found:
            sections.append({
                "id": found.group(1),
                "title": found.group(2),
                "text": body.strip(),
            })
    return sections


def get_words(text):
    """Lower-case words without stop words. 'Can I cancel?' -> {'cancel'}"""
    words = re.findall(r"[a-z]+", text.lower())
    result = set()
    for word in words:
        if word not in STOP_WORDS and len(word) > 2:
            # very small "stemming": cancelled -> cancel, invoices -> invoice
            for ending in ("ing", "led", "ed", "es", "s"):
                if word.endswith(ending) and len(word) - len(ending) >= 4:
                    word = word[: -len(ending)]
                    break
            result.add(word)
    return result


def retrieve_policy(question, top_k=3):
    """Return the top_k policy sections that share the most words with the question."""
    question_words = get_words(question)
    scored = []
    for section in load_policy_sections():
        title_words = get_words(section["title"])
        body_words = get_words(section["text"])
        # A word in the title counts double, because titles say what a section is about.
        score = 2 * len(question_words & title_words) + len(question_words & body_words)
        if score > 0:
            scored.append((score, section))

    # Sort by score, highest first, and keep the best few.
    scored.sort(key=lambda pair: pair[0], reverse=True)
    best_sections = []
    for score, section in scored[:top_k]:
        best_sections.append(section)
    return best_sections
