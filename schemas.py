"""
schemas.py
----------
The shape of the data the triage model must return.

Pydantic is a library that describes data with a Python class.
LangChain turns this class into a JSON schema and asks the model to fill it.

Rules we follow (because Groq's "strict" JSON mode needs them):
- every field is required (no default values)
- choices are written with Literal[...]
- no number limits like ge= or le=
"""

from typing import Literal

from pydantic import BaseModel, Field


class Triage(BaseModel):
    """What the customer wants, read from one message."""

    intent: Literal[
        "quote_request",
        "booking",
        "reschedule_or_cancel",
        "billing",
        "warranty_claim",
        "complaint",
        "other",
    ] = Field(description="The main reason the customer is writing.")

    urgency: Literal["low", "medium", "high"] = Field(
        description="high = same-day problem or water/heat lost, medium = within a few days, low = no rush."
    )

    job_type: Literal["leak", "blocked_drain", "boiler_repair", "bathroom_install", "other"] = Field(
        description="The plumbing job the message is about. Use 'other' if none fits."
    )

    language: str = Field(description="Language of the message in English, for example 'English', 'Spanish', 'Urdu'.")

    sentiment: Literal["positive", "neutral", "negative", "angry"] = Field(
        description="How the customer feels."
    )

    customer_name: str = Field(description="Customer name if given, otherwise 'unknown'.")

    customer_postcode: str = Field(description="5-digit zip code if given, otherwise 'unknown'.")

    preferred_time: str = Field(description="When they want the visit, otherwise 'not given'.")

    mentions_budget: bool = Field(
        description="True ONLY if the customer states a budget: a number, a spending limit, or words like "
        "'my budget is' or 'under $300'. Just asking how much something costs is NOT a budget (false)."
    )

    needs_human: bool = Field(
        description="True if a staff member must handle this personally (angry customer, legal threat, "
        "manager request, or something you cannot safely answer)."
    )

    confidence: Literal["low", "medium", "high"] = Field(
        description="How sure you are about the intent. 'low' if the message is vague or unclear."
    )

    summary: str = Field(description="One short sentence for staff that sums up the request.")
