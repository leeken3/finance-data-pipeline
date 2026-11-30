"""Transaction categorization using merchant rules and local Ollama."""

import json
import re
from urllib.request import Request, urlopen

from config.merchant_rules import MERCHANT_RULES
from config.settings import CATEGORIES, OLLAMA_MODEL, OLLAMA_URL


# Common prefixes added by banks and card processors.
TRANSACTION_PREFIXES = (
    "visa debit",
    "visa purchase",
    "debit purchase",
    "debit card purchase",
    "card purchase",
    "pos purchase",
    "point of sale",
    "pre authorized payment",
    "preauthorized payment",
    "purchase",
    "payment to",
    "payment",
    "interac purchase",
)

# Common location suffixes found in Canadian bank descriptions.
LOCATION_SUFFIXES = {
    "burnaby", "vancouver", "richmond", "surrey", "coquitlam",
    "delta", "langley", "new westminster", "north vancouver",
    "west vancouver", "port moody", "port coquitlam",
    "abbotsford", "victoria", "kelowna", "kamloops",
    "calgary", "edmonton", "toronto", "ottawa", "montreal",
    "winnipeg", "halifax", "canada", "bc", "ab", "on", "qc",
    "mb", "ns", "nb", "sk", "nl", "pe", "yt", "nt", "nu",
}

# Tokens commonly appended to merchant names by payment processors.
NOISE_TOKENS = {
    "debit", "credit", "visa", "mastercard", "purchase",
    "payment", "pos", "online", "mobile", "terminal",
    "transaction", "card", "store", "location",
}


def normalize_description(value: str) -> str:
    """
    Normalize a transaction description for exact-description matching.

    This retains the Stage 1 normalization behavior for compatibility.
    """
    return " ".join(
        value.lower().replace("&", " and ").replace("-", " ").replace("_", " ").split()
    )


def normalize_merchant_key(value: str) -> str:
    """
    Produce a stable merchant key from a bank transaction description.

    Removes common transaction prefixes, store numbers, payment metadata,
    and recognized location suffixes without reducing every merchant to
    only its first word.
    """
    if not value:
        return ""

    text = value.lower().replace("&", " and ")
    text = text.replace("_", " ").replace("-", " ")

    # Remove common bank / payment processor prefixes.
    for prefix in TRANSACTION_PREFIXES:
        pattern = rf"^{re.escape(prefix)}(?:\s+|$)"
        text = re.sub(pattern, "", text, count=1)

    # Normalize punctuation and whitespace.
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    tokens = text.split()

    # Remove standalone numbers such as store IDs and terminal numbers.
    tokens = [token for token in tokens if not token.isdigit()]

    # Remove common processor metadata.
    tokens = [token for token in tokens if token not in NOISE_TOKENS]

    # Remove known location suffixes, including multi-word city names.
    # This is deliberately conservative: only recognized suffixes are removed.
    changed = True
    while changed and tokens:
        changed = False
        for location in sorted(LOCATION_SUFFIXES, key=len, reverse=True):
            location_tokens = location.split()
            if len(tokens) >= len(location_tokens) and (
                    tokens[-len(location_tokens):] == location_tokens
            ):
                tokens = tokens[:-len(location_tokens)]
                changed = True
                break

    return " ".join(tokens).strip()


def merchant_rule_matches(words: str, marker: str) -> bool:
    """
    Match multi-word and branded names without false positives from short words.
    """
    marker = normalize_description(marker)
    if len(marker) <= 3:
        return (
                re.search(rf"(?<![a-z0-9]){re.escape(marker)}(?![a-z0-9])", words)
                is not None
        )
    return marker in words


def remember_category(con, user_id: int, description: str, category: str) -> None:
    """Persist a user's manual merchant-category correction."""
    merchant_key = normalize_merchant_key(description)

    if not merchant_key or category not in CATEGORIES:
        return

    con.execute(
        """
        INSERT INTO learned_categories (
            user_id, merchant_key, original_description, category
        )
        VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, merchant_key) DO UPDATE SET
            original_description=excluded.original_description,
                                                      category=excluded.category,
                                                      updated_at=CURRENT_TIMESTAMP
        """,
        (user_id, merchant_key, description.strip(), category),
    )


def category_for(description: str) -> str:
    """
    Determine a category using the built-in merchant rules.
    """
    words = normalize_description(description)

    return next(
        (
            category
            for category, markers in MERCHANT_RULES.items()
            if any(merchant_rule_matches(words, marker) for marker in markers)
        ),
        "Other",
    )


def categorize_descriptions(
        descriptions, user_id=None, db_factory=None, urlopen_func=urlopen
):
    """
    Categorize descriptions using learned merchant categories, prior transaction
    history, built-in rules, and finally Ollama for unknown merchants.
    """
    fallback = [category_for(description) for description in descriptions]

    if not descriptions:
        return []

    if user_id and db_factory:
        with db_factory() as con:
            learned_rows = con.execute(
                """
                SELECT merchant_key, category
                FROM learned_categories
                WHERE user_id=?
                """,
                (user_id,),
            ).fetchall()

            prior = con.execute(
                """
                SELECT description, category
                FROM transactions
                WHERE user_id=?
                """,
                (user_id,),
            ).fetchall()

        learned = {
            row["merchant_key"]: row["category"]
            for row in learned_rows
            if row["category"] in CATEGORIES
        }

        # Stage 1 compatibility: older learned records used normalized
        # full descriptions as their merchant_key.
        prior_categories = {
            normalize_description(row["description"]): row["category"]
            for row in prior
            if row["category"] in CATEGORIES
        }

        categorized = []

        for description, rule_category in zip(descriptions, fallback):
            merchant_key = normalize_merchant_key(description)
            exact_key = normalize_description(description)

            learned_category = learned.get(merchant_key)

            # If no canonical key exists, also try the old Stage 1 key.
            if learned_category is None:
                learned_category = learned.get(exact_key)

            # Keep the old transaction-history fallback for compatibility.
            historical_category = prior_categories.get(exact_key)

            categorized.append(
                learned_category
                or historical_category
                or rule_category
            )

        fallback = categorized

    unknown = [
        index
        for index, category in enumerate(fallback)
        if category == "Other"
    ]

    if not unknown:
        return fallback

    prompt = (
        "Categorize each merchant into exactly one of these categories: "
        f"{', '.join(CATEGORIES)}. "
        "Use Restaurants for cafes, bakeries, coffee shops, tea shops, bubble tea and food outlets. "
        "Use Bills for cable, internet, phone, telecom, utility, insurance and recurring membership charges. "
        "Prefer a specific category whenever merchant name gives a clear clue, "
        "and return ONLY a JSON array of category names in the same order. "
        f"Merchants: {json.dumps([descriptions[index] for index in unknown])}"
    )

    payload = json.dumps(
        {
            "model": OLLAMA_MODEL,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0},
        }
    ).encode()

    try:
        request = Request(
            OLLAMA_URL,
            data=payload,
            headers={"Content-Type": "application/json"},
        )

        with urlopen_func(request, timeout=20) as response:
            answer = json.loads(response.read().decode())["response"].strip()

        if answer.startswith("```"):
            answer = answer.split("```", 2)[1]
            if answer.startswith("json"):
                answer = answer[4:].strip()

        start = answer.find("[")
        end = answer.rfind("]")

        proposed = (
            json.loads(answer[start:end + 1])
            if start >= 0 and end >= start
            else []
        )

        if not isinstance(proposed, list) or len(proposed) != len(unknown):
            return fallback

        for position, index in enumerate(unknown):
            if proposed[position] in CATEGORIES:
                fallback[index] = proposed[position]

        return fallback

    except (OSError, ValueError, KeyError, json.JSONDecodeError):
        return fallback