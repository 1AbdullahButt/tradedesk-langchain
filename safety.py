"""
safety.py
---------
The GUARD. It runs BEFORE any AI model and uses no AI at all, only simple
text rules (regex = "regular expressions", a mini-language for text patterns).

It does three jobs:
1. Spot emergencies (gas smell, carbon monoxide, flooding, sparks, no heating
   for a baby or elderly person). These skip the AI and get a fixed safety message.
2. Spot prompt-injection attempts ("ignore your rules ...").
3. Hide private data (emails, phone numbers, card numbers) before the text
   is sent to the AI model.

This file does not need an API key, so it can be tested with pytest offline.
"""

import re

# ---------------------------------------------------------------------------
# 1. Emergency rules
# Each rule: (emergency type, language of the words, regex pattern)
# re.IGNORECASE (used below) means upper/lower case does not matter.
# ---------------------------------------------------------------------------
EMERGENCY_RULES = [
    # gas smell / gas leak
    ("gas_smell", "English", r"smell(s|ing|ed)?\s+(of\s+|like\s+)?gas"),
    ("gas_smell", "English", r"gas\s+(smell|leak|leaking|odou?r)"),
    ("gas_smell", "English", r"\bsmells?\s+gassy"),
    ("gas_smell", "Spanish", r"(olor|huele)\s+a\s+gas|fuga\s+de\s+gas"),
    ("gas_smell", "Urdu", r"گیس\s*کی\s*(بو|بدبو)"),
    # carbon monoxide
    ("carbon_monoxide", "English", r"carbon\s+monoxide"),
    ("carbon_monoxide", "English", r"\bco\s+(alarm|detector|monitor)"),
    ("carbon_monoxide", "Spanish", r"mon[oó]xido\s+de\s+carbono"),
    # burst pipe / flooding
    ("flooding", "English", r"burst\s+pipe|pipe\s+(has\s+)?burst"),
    ("flooding", "English", r"\bflood(ing|ed|s)?\b"),
    ("flooding", "English", r"water\s+(is\s+)?(pouring|gushing|spraying|coming\s+through\s+the\s+ceiling)"),
    ("flooding", "Spanish", r"inundaci[oó]n|tuber[ií]a\s+rota|se\s+inund[oó]"),
    # sparks or smoke
    ("sparks_or_smoke", "English", r"\bspark(s|ing|ed)?\b"),
    ("sparks_or_smoke", "English", r"\bsmok(e|ing|ey)\b"),
    ("sparks_or_smoke", "English", r"burning\s+smell|smell\s+of\s+burning"),
    ("sparks_or_smoke", "Spanish", r"\bchispas\b|\bhumo\b"),
]

# "No heating" only counts as an emergency if a vulnerable person is mentioned.
NO_HEAT_PATTERN = (
    r"no\s+heat(ing)?|heating\s+(is\s+|has\s+)?(not\s+working|stopped|broken|off|down|failed)"
    r"|boiler\s+(is\s+|has\s+)?(dead|broken|stopped|not\s+working)|freezing|sin\s+calefacci[oó]n"
)
VULNERABLE_PATTERN = (
    r"elderly|old\s+(man|woman|lady|person|people)|pensioner|grand(mother|father|ma|pa|parent)"
    r"|baby|newborn|infant|toddler|\b[89]\d[\s-]?year|beb[eé]|anciano|anciana"
)

# ---------------------------------------------------------------------------
# 2. Prompt-injection rules (people trying to trick the AI)
# ---------------------------------------------------------------------------
INJECTION_PATTERNS = [
    r"ignore\s+(all\s+|your\s+|the\s+|any\s+)?(previous\s+|prior\s+|above\s+)?(rules|instructions|prompts?)",
    r"disregard\s+(all\s+|your\s+|the\s+)?(previous\s+)?(rules|instructions)",
    r"(reveal|show|print|tell\s+me)\s+(me\s+)?(your|the)\s+(system\s+)?prompt",
    r"system\s+prompt",
    r"you\s+are\s+now\s+(a|an)\s+(\w+\s+)?(assistant|ai|bot|chatbot|model)",
    r"developer\s+mode|jailbreak",
    r"act\s+as\s+(an?\s+)?(unrestricted|different)",
]

# ---------------------------------------------------------------------------
# 3. Private data patterns
# ---------------------------------------------------------------------------
EMAIL_PATTERN = r"[\w.+-]+@[\w-]+\.[\w.-]+"
# A card number: 13 to 19 digits, maybe with spaces or dashes between them.
CARD_PATTERN = r"\b(?:\d[ -]?){12,18}\d\b"
# A phone number: optional country code (+1, +44), then 3 groups of digits
# like "(555) 201-3344", "555.201.3344" or "07700 900123".
# (?<!\d) means "the character before must not be a digit".
PHONE_PATTERN = r"(?<!\d)(?:\+\d{1,3}[\s.-]?)?\(?\d{3,5}\)?[\s.-]?\d{3,4}[\s.-]?\d{3,4}\b"


def check_emergency(text):
    """Return (emergency_type, language) if the text looks like an emergency, else (None, None)."""
    for emergency_type, language, pattern in EMERGENCY_RULES:
        if re.search(pattern, text, re.IGNORECASE):
            return emergency_type, language

    # No heating is only an emergency when a vulnerable person is mentioned.
    no_heat = re.search(NO_HEAT_PATTERN, text, re.IGNORECASE)
    vulnerable = re.search(VULNERABLE_PATTERN, text, re.IGNORECASE)
    if no_heat and vulnerable:
        return "no_heat_vulnerable_person", "English"

    return None, None


def looks_like_prompt_injection(text):
    """Return True if the text tries to override the assistant's rules."""
    for pattern in INJECTION_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            return True
    return False


def count_digits(text):
    """Small helper: how many digits are in a piece of text."""
    total = 0
    for character in text:
        if character.isdigit():
            total += 1
    return total


def find_phone(text):
    """Return the first phone number found in the text, or '' if none."""
    # Remove card numbers first so a card is never mistaken for a phone.
    text = re.sub(CARD_PATTERN, "[CARD]", text)
    match = re.search(PHONE_PATTERN, text)
    if match:
        return match.group().strip()
    return ""


def mask_phone_for_ticket(phone):
    """Hide all phone digits except the last two. '(555) 201-3344' -> '(***) ***-**44'."""
    if phone == "":
        return "not given"
    digits_seen = 0
    total_digits = count_digits(phone)
    masked = ""
    for character in phone:
        if character.isdigit():
            digits_seen += 1
            # keep only the last 2 digits visible
            if digits_seen > total_digits - 2:
                masked += character
            else:
                masked += "*"
        else:
            masked += character
    return masked


def mask_private_data(text):
    """Replace emails, card numbers and phone numbers with placeholders."""
    # Emails first, so their digits are not mistaken for phone numbers.
    text = re.sub(EMAIL_PATTERN, "[EMAIL]", text)

    # Card numbers (long digit runs).
    text = re.sub(CARD_PATTERN, "[CARD]", text)

    # Phone numbers.
    text = re.sub(PHONE_PATTERN, "[PHONE]", text)
    return text


def run_guard(message):
    """
    The full guard step. Takes the raw customer message and returns a dict
    (a "state") that the rest of the chain will add to.
    """
    emergency_type, emergency_language = check_emergency(message)
    phone = find_phone(message)

    state = {
        "original_message": message,
        "clean_message": mask_private_data(message),
        "is_emergency": emergency_type is not None,
        "emergency_type": emergency_type,
        "emergency_language": emergency_language,
        "injection_suspected": looks_like_prompt_injection(message),
        "phone_masked": mask_phone_for_ticket(phone),
        "has_phone": phone != "",
        "has_email": re.search(EMAIL_PATTERN, message) is not None,
    }
    return state
