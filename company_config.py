"""
company_config.py
-----------------
All the facts about the (fictional) company live in this one file.

"White-label" idea: if you copy this project for an HVAC or solar company,
you only change THIS file and kb/policy.md. The chain code stays the same.

All names, numbers and zip codes here are invented examples.
"""

# ---- Basic company details ----
COMPANY_NAME = "Northbridge Plumbing & Heating"
COMPANY_PHONE = "(555) 010-2468"          # fictional 555 number
COMPANY_EMAIL = "help@northbridge-example.com"
OPENING_HOURS = "Office: Mon-Fri 8am-6pm, Sat 9am-1pm. Emergency line: 24/7."
CURRENCY = "USD"

# ---- Where we work ----
# We only send engineers to these zip codes (example zips).
SERVICE_AREA_ZIPS = [
    "40101", "40102", "40103", "40104", "40105",
    "40106", "40107", "40108", "40109", "40110",
]

# ---- Prices ----
CALL_OUT_FEE = 89            # fixed fee for coming to the property
HOURLY_RATE = 95             # normal labour rate per hour
URGENT_HOURLY_RATE = 140     # same-day / out-of-hours labour rate per hour

# ---- Job types ----
# For each job type: a nice label, how many hours it usually takes (min, max),
# and how valuable the job is to the business (used for lead scoring).
JOB_TYPES = {
    "leak": {
        "label": "Leak repair (taps, pipes, radiator valves)",
        "min_hours": 1,
        "max_hours": 2,
        "job_value": "low",
    },
    "blocked_drain": {
        "label": "Blocked drain or sink clearance",
        "min_hours": 1,
        "max_hours": 3,
        "job_value": "low",
    },
    "boiler_repair": {
        "label": "Boiler diagnosis and repair",
        "min_hours": 2,
        "max_hours": 4,
        "job_value": "medium",
    },
    "bathroom_install": {
        "label": "Full bathroom installation",
        "min_hours": 24,
        "max_hours": 40,
        "job_value": "high",
    },
    "other": {
        "label": "General plumbing visit (to be assessed on site)",
        "min_hours": 1,
        "max_hours": 3,
        "job_value": "low",
    },
}
