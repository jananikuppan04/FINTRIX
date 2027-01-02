
"""Deterministic, read-only payment promise extraction.

No financial data is created or modified by this service.
"""

import re
import unicodedata

from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from app.schemas.commitment_preview import (
    CommitmentDraft,
    CommitmentPreviewResponse,
    PreviewClient,
    PreviewProduct,
)


MONTH_NAMES = {
    "january": 1, "jan": 1, "ஜனவரி": 1,
    "february": 2, "feb": 2, "பிப்ரவரி": 2,
    "march": 3, "mar": 3, "மார்ச்": 3,
    "april": 4, "apr": 4, "ஏப்ரல்": 4,
    "may": 5, "மே": 5,
    "june": 6, "jun": 6, "ஜூன்": 6,
    "july": 7, "jul": 7, "ஜூலை": 7,
    "august": 8, "aug": 8, "ஆகஸ்ட்": 8,
    "september": 9, "sep": 9, "sept": 9, "செப்டம்பர்": 9,
    "october": 10, "oct": 10, "அக்டோபர்": 10,
    "november": 11, "nov": 11, "நவம்பர்": 11,
    "december": 12, "dec": 12, "டிசம்பர்": 12,
}

MONTH = "|".join(
    re.escape(m)
    for m in sorted(MONTH_NAMES, key=len, reverse=True)
)

DATE_PATTERNS = [
    (
        "iso",
        re.compile(r"(?<!\w)(?P<value>\d{4}-\d{2}-\d{2})(?!\w)"),
    ),
    (
        "indian",
        re.compile(
            r"(?<!\w)(?P<day>\d{1,2})/(?P<month>\d{1,2})/"
            r"(?P<year>\d{4})(?!\w)"
        ),
    ),
    (
        "named",
        re.compile(
            rf"(?<!\w)(?P<month>{MONTH})\s+"
            r"(?P<day>\d{1,2})(?:st|nd|rd|th)?"
            r"(?:[\s,]+(?P<year>\d{4}))?(?!\w)"
        ),
    ),
    (
        "named",
        re.compile(
            r"(?<!\w)(?P<day>\d{1,2})(?:st|nd|rd|th)?\s+"
            rf"(?P<month>{MONTH})"
            r"(?:[\s,]+(?P<year>\d{4}))?(?!\w)"
        ),
    ),
    (
        "relative",
        re.compile(
            r"(?<!\w)(?P<value>today|tomorrow|இன்று|நாளை|naalaiku)(?!\w)"
        ),
    ),
]

NUMBER = r"[0-9]+(?:,[0-9]+)*(?:\.[0-9]+)?"

CURRENCY = r"(?:₹|inr\b|rs\.?(?!\w)|rupees?\b|ரூபாய்|ரூ\.?)"

AMOUNT_PATTERNS = [
    re.compile(
        rf"(?<!\w){CURRENCY}\s*(?P<amount>{NUMBER})(?!\w)"
    ),
    re.compile(
        rf"(?<![\w.,+\-])(?P<amount>{NUMBER})\s*{CURRENCY}"
    ),
]

VALID_NUMBER = re.compile(
    r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+|"
    r"[0-9]{1,2}(?:,[0-9]{2})*,[0-9]{3})"
    r"(?:\.[0-9]{1,2})?"
)

CLIENT_ID = re.compile(
    r"(?<!\w)c(?:[0-9]+|-[a-z0-9]+)(?!\w)"
)

PRODUCT_ID = re.compile(
    r"(?<!\w)(?:sip|pol)(?:[0-9]+|-[a-z0-9]+)(?!\w)"
)

UNCERTAIN = re.compile(
    r"\b(?:not|never|maybe|might|possibly|approximately|"
    r"about|around|partial|or|if|unless|instead|minus|"
    r"between|cancelled|refunded|guaranteed)\b"
    r"|இல்லை|மாட்டார்|மாட்டேன்|maattaru|pannamatta|%"
)


def normalize(value):
    return " ".join(
        unicodedata.normalize("NFKC", value or "").casefold().split()
    )


def contains(text, value):
    value = normalize(value)

    return bool(value and re.search(
        rf"(?<!\w){re.escape(value)}(?!\w)", text
    ))


def extract_date(text, today):
    found = []

    for kind, pattern in DATE_PATTERNS:
        for match in pattern.finditer(text):
            fields = match.groupdict()
            note = None

            try:
                if kind == "iso":
                    value = date.fromisoformat(fields["value"])

                elif kind == "relative":
                    value = today + timedelta(
                        days=0 if fields["value"] in ("today", "இன்று") else 1
                    )

                    note = "Relative date resolved using the server's current date."

                else:
                    month = (
                        int(fields["month"])
                        if kind == "indian"
                        else MONTH_NAMES[fields["month"]]
                    )

                    year = (
                        int(fields["year"])
                        if fields.get("year")
                        else today.year
                    )

                    value = date(year, month, int(fields["day"]))

                    if not fields.get("year"):
                        note = f"No year stated; interpreted as {year}."

            except (ValueError, KeyError):
                value = None

            found.append((value, match.span(), note))

    if len(found) != 1 or found[0][0] is None:
        return None

    return found[0]


def extract_amount(text, date_span=None):
    found = {}

    for pattern in AMOUNT_PATTERNS:
        for match in pattern.finditer(text):
            start, end = match.span("amount")

            if date_span is not None:
                date_start, date_end = date_span

                if start < date_end and end > date_start:
                    continue

            found[(start, end)] = match.group("amount")

    if len(found) != 1:
        return None

    span, raw = next(iter(found.items()))

    if not VALID_NUMBER.fullmatch(raw):
        return None

    try:
        paise = Decimal(raw.replace(",", "")) * 100
    except InvalidOperation:
        return None

    if not 0 < paise <= 100_000_000_000:
        return None

    if paise != paise.to_integral_value():
        return None

    return int(paise), span


def database_amount(value):
    try:
        paise = Decimal(str(value)) * 100

        if (
            paise.is_finite()
            and 0 < paise <= 100_000_000_000
            and paise == paise.to_integral_value()
        ):
            return int(paise)

    except (InvalidOperation, ValueError):
        pass

    return None


def preview_commitment(agent_id, payload, client_service, today):
    text = normalize(payload.text)

    def clarify(message, clients=None, products=None):
        return CommitmentPreviewResponse(
            agent_id=agent_id,
            as_of=today,
            decision="clarify",
            message=message,
            client_options=clients or [],
            product_options=products or [],
        )

    if (
        UNCERTAIN.search(text)
        or "?" in text
        or re.search(r"\b(?:won't|cannot|can't|could|would)\b", text)
        or re.search(r"(?<!\w)[+\-−]\s*(?:₹\s*)?[0-9]", text)
    ):
        return clarify(
            "The statement is uncertain or conditional. "
            "Please provide one confirmed payment promise."
        )

    if not any(contains(text, phrase) for phrase in (
        "promise", "promised", "commitment", "will pay",
        "pannuvaaru", "pannuvaar", "pannuvaru",
        "pannuvanga", "pannuren",
        "செலுத்துவார்", "கட்டுவார்", "செலுத்துவேன்",
    )):
        return clarify("State the client's payment promise explicitly.")

    clients = client_service.list_assigned_clients(
        agent_id=agent_id
    ).clients

    explicit_ids = set(CLIENT_ID.findall(text))
    name_matches = [
        client for client in clients if contains(text, client.name)
    ]

    towns = {
        normalize(client.town)
        for client in clients
        if contains(text, client.town)
    }

    if (
        len(explicit_ids) > 1
        or len(towns) > 1
        or len({normalize(c.name) for c in name_matches}) > 1
    ):
        return clarify("Mention only one client and location.")

    if explicit_ids:
        matches = [
            client for client in clients
            if normalize(client.client_id) in explicit_ids
        ]

        if matches and any(
            normalize(other.name) != normalize(matches[0].name)
            for other in name_matches
        ):
            return clarify("Client ID and stated name conflict.")

    else:
        matches = name_matches

    if towns:
        matches = [
            client for client in matches
            if normalize(client.town) in towns
        ]

    if len(matches) != 1:
        return clarify(
            "Mention one assigned client's full name and town or exact client ID.",
            clients=[
                PreviewClient(
                    client_id=c.client_id, name=c.name, town=c.town
                )
                for c in matches
            ],
        )

    client = matches[0]

    product_types = set()

    if any(contains(text, term) for term in (
        "sip", "mutual fund", "systematic investment plan", "எஸ்ஐபி"
    )):
        product_types.add("sip")

    if any(contains(text, term) for term in (
        "insurance", "policy", "premium", "காப்பீடு", "பிரீமியம்"
    )):
        product_types.add("insurance")

    ids = set(PRODUCT_ID.findall(text))

    if len(ids) > 1 or len(product_types) > 1:
        return clarify("Mention exactly one financial product.")

    products = []

    for record in client.sip_records:
        amount = database_amount(record.amount_inr)

        if (
            record.client_id == client.client_id
            and record.status.strip().lower() == "active"
            and amount is not None
        ):
            products.append(PreviewProduct(
                product_type="sip",
                product_id=record.sip_id,
                label=record.fund_name,
                amount_paise=amount,
            ))

    for record in client.insurance_policies:
        amount = database_amount(record.premium_inr)

        if (
            record.client_id == client.client_id
            and record.status.strip().lower() == "active"
            and amount is not None
        ):
            products.append(PreviewProduct(
                product_type="insurance",
                product_id=record.policy_id,
                label=record.policy_name,
                amount_paise=amount,
            ))

    if ids:
        products = [
            p for p in products
            if normalize(p.product_id) in ids
        ]

    if product_types:
        products = [
            p for p in products
            if p.product_type in product_types
        ]

    if not ids and not product_types:
        return clarify(
            "Specify SIP, insurance, or the exact financial record ID.",
            products=products,
        )

    if len(products) != 1:
        return clarify(
            "Specify one eligible active financial record by its ID.",
            products=products,
        )

    product = products[0]

    parsed_date = extract_date(text, today)

    if parsed_date is None:
        return clarify(
            "Provide one valid promised date, such as 12 January 2027."
        )

    due_date, date_span, note = parsed_date

    parsed_amount = extract_amount(text, date_span=date_span)

    if parsed_amount is None:
        return clarify(
            "Provide one exact amount in digits with rupees, INR or ₹."
        )

    amount_paise, amount_span = parsed_amount

    if amount_paise != product.amount_paise:
        return clarify(
            "Spoken amount differs from the recorded financial amount.",
            products=products,
        )

    if due_date < today:
        return clarify(
            "The promised date is in the past. "
            "Please state the intended future date with its year."
        )

    # Do not silently ignore additional numeric values.
    digits_check = list(text)

    for start, end in (amount_span, date_span):
        digits_check[start:end] = " " * (end - start)

    remaining = "".join(digits_check)
    remaining = CLIENT_ID.sub(" ", remaining)
    remaining = PRODUCT_ID.sub(" ", remaining)

    if re.search(r"\d", remaining):
        return clarify(
            "Additional numbers were detected. "
            "State only one payment amount and promised date."
        )

    return CommitmentPreviewResponse(
        agent_id=agent_id,
        as_of=today,
        decision="ready",
        message="Review this extracted payment promise before saving.",
        draft=CommitmentDraft(
            client_id=client.client_id,
            client_name=client.name,
            town=client.town,
            product_type=product.product_type,
            product_id=product.product_id,
            product_label=product.label,
            amount_paise=amount_paise,
            due_date=due_date,
            confirmed=False,
        ),
        notes=[note] if note else [],
    )
