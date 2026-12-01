"""
add_guest_cli.py  —  CLI for testing guest lookup and guest creation.

Usage
-----
# Lookup (read-only):
  python add_guest_cli.py lookup "anna smith"
  python add_guest_cli.py lookup "ANNA SMITH"
  python add_guest_cli.py lookup "  Anna   Smith  "

# Add guest (interactive two-step preview → confirm):
  python add_guest_cli.py add

# Add guest non-interactively (useful for scripting; prompts skipped):
  python add_guest_cli.py add --name "Jane Doe" --dob "1990-03-15" \
      --phone "+1-555-000-1111" --email "jane@example.com" \
      --bed King --view Sea

Credentials must be set in the environment before running:
  AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_SESSION_TOKEN (if SSO),
  DYNAMODB_REGION (defaults to us-east-2).
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import boto3

# Make src importable when run from the project root.
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from src.name_utils import find_guest_by_name


def _get_tables():
    region = os.environ.get("DYNAMODB_REGION", "us-east-2")
    db = boto3.resource("dynamodb", region_name=region)
    return db.Table("Hotel_Guests"), db.Table("Hotel_Reservations"), region


# ---------------------------------------------------------------------------
# lookup sub-command
# ---------------------------------------------------------------------------

def cmd_lookup(args):
    guest_table, _, region = _get_tables()
    print(f"[lookup] region={region}  query={args.name!r}")
    result = find_guest_by_name(guest_table, args.name)

    if result["found"] is True:
        item = result["item"]
        print("[lookup] FOUND")
        print(f"  canonicalName : {result['canonicalName']!r}")
        print(f"  dob           : {item.get('dob')!r}")
        print(f"  loyaltyTier   : {item.get('loyaltyTier')!r}")
        print(f"  vipFlag       : {item.get('vipFlag')!r}")
        print(f"  preferredBedType: {item.get('preferredBedType')!r}")
        print(f"  preferredView : {item.get('preferredView')!r}")
    elif result["found"] == "ambiguous":
        print("[lookup] AMBIGUOUS")
        print(f"  matches: {result['matches']}")
        print(f"  message: {result['message']}")
    else:
        print("[lookup] NOT FOUND")
        print(f"  message: {result['message']}")


# ---------------------------------------------------------------------------
# add sub-command
# ---------------------------------------------------------------------------

def _prompt(label: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    val = input(f"  {label}{suffix}: ").strip()
    return val if val else default


def cmd_add(args):
    guest_table, _, region = _get_tables()
    print(f"[add-guest] region={region}")

    # Collect fields — from CLI flags when given, otherwise interactively.
    if args.name:
        raw_name = args.name.strip()
    else:
        raw_name = input("  Full name (required): ").strip()
        if not raw_name:
            print("[add-guest] ERROR: name is required.")
            sys.exit(1)

    if args.dob:
        raw_dob = args.dob.strip()
    else:
        raw_dob = input("  Date of birth (YYYY-MM-DD, required): ").strip()
        if not raw_dob:
            print("[add-guest] ERROR: dob is required.")
            sys.exit(1)

    phone   = args.phone   if args.phone   else _prompt("Phone number (optional)")
    email   = args.email   if args.email   else _prompt("Email (optional)")
    bed     = args.bed     if args.bed     else _prompt("Preferred bed type (optional, e.g. King)")
    view    = args.view    if args.view    else _prompt("Preferred view (optional, e.g. Sea)")
    lang    = args.lang    if args.lang    else _prompt("Preferred language (optional)", "en-US")

    # Reuse the ToolProcessor handler directly — no audio/Bedrock needed.
    # Import here to avoid pulling in pyaudio at module level.
    from hotel_agent import ToolProcessor
    tp = ToolProcessor()

    # --- Step 1: preview (confirmed=False) ---
    payload_preview = {
        "guestName": raw_name,
        "dob":       raw_dob,
        "phoneNumber": phone,
        "email":       email,
        "preferredBedType": bed,
        "preferredView":    view,
        "preferredLanguage": lang,
        "confirmed": False,
    }
    result_preview = tp._execute_add_guest(payload_preview)

    if "error" in result_preview:
        print(f"[add-guest] ERROR: {result_preview['error']}")
        sys.exit(1)

    # Print the preview for the operator to verify.
    print("\n[add-guest] Preview — please confirm these details:")
    preview = result_preview.get("preview", {})
    for k, v in preview.items():
        print(f"  {k}: {v!r}")
    print(f"\n  Note: loyaltyTier and vipFlag are set by the system, not by this form.")

    # --- Step 2: explicit confirmation ---
    if args.yes:
        answer = "yes"
        print("  (--yes flag: auto-confirming)")
    else:
        answer = input("\n  Create this guest? [yes/no]: ").strip().lower()

    if answer not in ("yes", "y"):
        print("[add-guest] Cancelled. No record was created.")
        sys.exit(0)

    # --- Step 3: actual write (confirmed=True) ---
    payload_confirm = dict(payload_preview)
    payload_confirm["confirmed"] = True
    result_final = tp._execute_add_guest(payload_confirm)

    if "error" in result_final:
        print(f"[add-guest] ERROR: {result_final['error']}")
        sys.exit(1)

    print(f"\n[add-guest] SUCCESS: {result_final['message']}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Hotel guest lookup and creation CLI"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # lookup
    p_lookup = sub.add_parser("lookup", help="Look up a guest by name (case-insensitive)")
    p_lookup.add_argument("name", help='Guest name, e.g. "anna smith"')

    # add
    p_add = sub.add_parser("add", help="Add a new guest (interactive or via flags)")
    p_add.add_argument("--name",  help="Full name")
    p_add.add_argument("--dob",   help="Date of birth YYYY-MM-DD")
    p_add.add_argument("--phone", help="Phone number")
    p_add.add_argument("--email", help="Email address")
    p_add.add_argument("--bed",   help="Preferred bed type")
    p_add.add_argument("--view",  help="Preferred view")
    p_add.add_argument("--lang",  help="Preferred language (default en-US)")
    p_add.add_argument("--yes",   action="store_true",
                       help="Skip confirmation prompt (for scripted tests)")

    args = parser.parse_args()

    if args.command == "lookup":
        cmd_lookup(args)
    elif args.command == "add":
        cmd_add(args)


if __name__ == "__main__":
    main()
