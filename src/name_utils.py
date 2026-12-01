"""
src/name_utils.py
-----------------
Case-insensitive guest-name matching against Hotel_Guests.

Design decisions:
- normalize() uses casefold() (Unicode-aware lowercase) and collapses
  internal whitespace.  It never applies title() because that would
  silently change the display name.
- The original stored guestName is preserved as-is; normalization is
  only used for comparison, never for writing.
- find_guest_by_name() does a DynamoDB scan and compares the normalised
  form of every stored key against the normalised form of the input.
  For the demo scale (a handful of records) a full scan is acceptable.
- If exactly one match is found, the canonical stored name is returned
  so callers can pass it to get_item and reservation scans.
- If multiple records normalise to the same string, all matches are
  returned and the caller must ask the guest for clarification.
"""

from __future__ import annotations

import re
from typing import Any


# ---------------------------------------------------------------------------
# Public helpers
# ---------------------------------------------------------------------------

def normalize(name: str) -> str:
    """
    Return a comparison-safe form of *name*:
      - strip leading/trailing whitespace
      - collapse any run of internal whitespace to a single space
      - casefold (Unicode-aware lowercase)

    The result is never written to the database; it is only used for
    equality comparisons.

    >>> normalize("  Anna   Smith  ")
    'anna smith'
    >>> normalize("ANNA SMITH")
    'anna smith'
    >>> normalize("anna smith")
    'anna smith'
    """
    if not isinstance(name, str):
        return ""
    stripped = name.strip()
    collapsed = re.sub(r"\s+", " ", stripped)
    return collapsed.casefold()


def find_guest_by_name(
    guest_table,
    raw_name: str,
) -> dict[str, Any]:
    """
    Case-insensitive lookup of a guest in *guest_table*.

    Returns one of:
      {"found": False, "message": "..."}
      {"found": True,  "canonicalName": "<stored guestName>", "item": {...}}
      {"found": "ambiguous", "matches": ["Name A", "Name B"], "message": "..."}

    The caller decides what to do with an ambiguous result.  This function
    never chooses automatically.
    """
    target = normalize(raw_name)
    if not target:
        return {"found": False, "message": "Guest name must not be empty."}

    # Scan the whole table (acceptable for demo scale).
    response = guest_table.scan(ProjectionExpression="guestName")
    all_names: list[str] = [
        item["guestName"]
        for item in response.get("Items", [])
        if "guestName" in item
    ]

    # Handle DynamoDB pagination (LastEvaluatedKey).
    while "LastEvaluatedKey" in response:
        response = guest_table.scan(
            ProjectionExpression="guestName",
            ExclusiveStartKey=response["LastEvaluatedKey"],
        )
        all_names.extend(
            item["guestName"]
            for item in response.get("Items", [])
            if "guestName" in item
        )

    matches = [n for n in all_names if normalize(n) == target]

    if not matches:
        return {"found": False, "message": f"No guest found matching '{raw_name}'."}

    if len(matches) > 1:
        return {
            "found": "ambiguous",
            "matches": matches,
            "message": (
                f"Multiple guests match '{raw_name}': {', '.join(matches)}. "
                "Please clarify which guest you mean."
            ),
        }

    canonical = matches[0]
    full_response = guest_table.get_item(Key={"guestName": canonical})
    item = full_response.get("Item", {})
    return {"found": True, "canonicalName": canonical, "item": item}
