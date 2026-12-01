"""
tests/test_name_and_guest.py

Pure-Python tests — no real AWS calls, no audio hardware.

Covers:
  1. normalize()         — trim, collapse, casefold
  2. find_guest_by_name()— found / not found / ambiguous (mocked table)
  3. _execute_check_guest via ToolProcessor (mocked table)
  4. _execute_add_guest  — validation, duplicate check, preview, write
  5. _execute_check_reservation_status name normalisation
"""

from __future__ import annotations

import datetime
import json
import sys
import os
import unittest
from decimal import Decimal
from unittest.mock import MagicMock, patch, call

# Make project root importable.
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from src.name_utils import normalize, find_guest_by_name


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_guest_table(stored_names: list[str], full_items: dict | None = None):
    """
    Build a mock DynamoDB Table whose scan() returns *stored_names* and
    whose get_item() returns the full item from *full_items* (keyed by name).
    """
    table = MagicMock()

    # scan returns only guestName projections (as find_guest_by_name requests)
    table.scan.return_value = {
        "Items": [{"guestName": n} for n in stored_names]
    }

    # get_item returns the full record when available
    full_items = full_items or {}
    anna_default = {
        "guestName": "Anna Smith",
        "dob": "1991-06-05",
        "loyaltyTier": "Gold",
        "phoneNumber": "+1-555-111-2222",
        "email": "anna.smith@example.com",
        "preferredLanguage": "en-US",
        "preferredBedType": "King",
        "preferredView": "Sea",
        "vipFlag": True,
    }
    merged = {"Anna Smith": anna_default, **full_items}

    def _get_item(Key, **_kwargs):
        name = Key.get("guestName")
        item = merged.get(name)
        return {"Item": item} if item else {}

    table.get_item.side_effect = _get_item
    return table


def _make_tp(guest_table, res_table=None):
    """
    Build a ToolProcessor with mocked boto3.resource so no AWS calls are made.
    """
    import boto3
    import hotel_agent

    fake_db = MagicMock()
    def _table(name):
        if name == "Hotel_Guests":
            return guest_table
        return res_table or MagicMock()
    fake_db.Table.side_effect = _table

    with patch.object(boto3, "resource", return_value=fake_db):
        tp = hotel_agent.ToolProcessor()
    # Replace the internal table references in case the patch scope closed.
    tp.guest_table = guest_table
    tp.reservation_table = res_table or MagicMock()
    return tp


# ===========================================================================
# 1. normalize()
# ===========================================================================

class TestNormalize(unittest.TestCase):

    def test_exact_match_unchanged(self):
        self.assertEqual(normalize("Anna Smith"), "anna smith")

    def test_all_caps(self):
        self.assertEqual(normalize("ANNA SMITH"), "anna smith")

    def test_all_lower(self):
        self.assertEqual(normalize("anna smith"), "anna smith")

    def test_leading_trailing_spaces(self):
        self.assertEqual(normalize("  Anna Smith  "), "anna smith")

    def test_collapsed_internal_spaces(self):
        self.assertEqual(normalize("  Anna   Smith  "), "anna smith")

    def test_empty_string(self):
        self.assertEqual(normalize(""), "")

    def test_non_string(self):
        self.assertEqual(normalize(None), "")  # type: ignore[arg-type]

    def test_unicode_casefold(self):
        # ß casefolds to ss
        self.assertEqual(normalize("Straße"), "strasse")


# ===========================================================================
# 2. find_guest_by_name()
# ===========================================================================

class TestFindGuestByName(unittest.TestCase):

    def _table(self, stored_names, full_items=None):
        return _make_guest_table(stored_names, full_items)

    def test_exact_name(self):
        t = self._table(["Anna Smith"])
        r = find_guest_by_name(t, "Anna Smith")
        self.assertTrue(r["found"])
        self.assertEqual(r["canonicalName"], "Anna Smith")

    def test_lowercase_input(self):
        t = self._table(["Anna Smith"])
        r = find_guest_by_name(t, "anna smith")
        self.assertTrue(r["found"])
        self.assertEqual(r["canonicalName"], "Anna Smith")

    def test_uppercase_input(self):
        t = self._table(["Anna Smith"])
        r = find_guest_by_name(t, "ANNA SMITH")
        self.assertTrue(r["found"])
        self.assertEqual(r["canonicalName"], "Anna Smith")

    def test_extra_spaces(self):
        t = self._table(["Anna Smith"])
        r = find_guest_by_name(t, "  Anna   Smith  ")
        self.assertTrue(r["found"])
        self.assertEqual(r["canonicalName"], "Anna Smith")

    def test_not_found(self):
        t = self._table(["Anna Smith"])
        r = find_guest_by_name(t, "John Doe")
        self.assertFalse(r["found"])
        self.assertIn("No guest found", r["message"])

    def test_ambiguous_returns_all_matches(self):
        # Two records that normalise identically
        stored = ["Anna Smith", "anna smith"]
        t = self._table(stored)
        r = find_guest_by_name(t, "Anna Smith")
        self.assertEqual(r["found"], "ambiguous")
        self.assertIn("Anna Smith", r["matches"])
        self.assertIn("anna smith", r["matches"])

    def test_empty_name(self):
        t = self._table(["Anna Smith"])
        r = find_guest_by_name(t, "")
        self.assertFalse(r["found"])

    def test_returned_item_has_dob(self):
        t = self._table(["Anna Smith"])
        r = find_guest_by_name(t, "Anna Smith")
        self.assertEqual(r["item"]["dob"], "1991-06-05")


# ===========================================================================
# 3. _execute_check_guest (ToolProcessor, mocked)
# ===========================================================================

class TestExecuteCheckGuest(unittest.TestCase):

    def setUp(self):
        self.guest_table = _make_guest_table(["Anna Smith"])
        self.tp = _make_tp(self.guest_table)

    def _call(self, name):
        return self.tp._execute_check_guest({"guestName": name})

    def test_exact_name_found(self):
        r = self._call("Anna Smith")
        self.assertTrue(r["found"])
        self.assertEqual(r["dob"], "1991-06-05")

    def test_lowercase_found(self):
        r = self._call("anna smith")
        self.assertTrue(r["found"])
        self.assertEqual(r["canonicalName"], "Anna Smith")

    def test_uppercase_found(self):
        r = self._call("ANNA SMITH")
        self.assertTrue(r["found"])

    def test_extra_spaces_found(self):
        r = self._call("  Anna   Smith  ")
        self.assertTrue(r["found"])

    def test_unknown_name_not_found(self):
        r = self._call("John Doe")
        self.assertFalse(r["found"])

    def test_missing_name_error(self):
        r = self.tp._execute_check_guest({})
        self.assertIn("error", r)

    def test_ambiguous_returns_flag(self):
        t = _make_guest_table(["Anna Smith", "anna smith"])
        tp = _make_tp(t)
        r = tp._execute_check_guest({"guestName": "Anna Smith"})
        self.assertFalse(r["found"])
        self.assertTrue(r.get("ambiguous"))
        self.assertIn("matches", r)

    def test_result_is_json_serialisable(self):
        r = self._call("Anna Smith")
        json.dumps(r)  # must not raise


# ===========================================================================
# 4. _execute_add_guest (mocked write, no AWS)
# ===========================================================================

class TestExecuteAddGuest(unittest.TestCase):

    def _make_tp_for_add(self, stored_names=None):
        """ToolProcessor with an empty guest table (no existing guests by default)."""
        stored = stored_names if stored_names is not None else []
        gt = _make_guest_table(stored)
        gt.put_item = MagicMock(return_value={})   # successful write by default
        return _make_tp(gt), gt

    # --- validation ---

    def test_missing_name(self):
        tp, _ = self._make_tp_for_add()
        r = tp._execute_add_guest({"dob": "1990-01-01"})
        self.assertIn("error", r)
        self.assertIn("guestName", r["error"])

    def test_missing_dob(self):
        tp, _ = self._make_tp_for_add()
        r = tp._execute_add_guest({"guestName": "Jane Doe"})
        self.assertIn("error", r)
        self.assertIn("dob", r["error"])

    def test_dob_wrong_format(self):
        tp, _ = self._make_tp_for_add()
        r = tp._execute_add_guest({"guestName": "Jane Doe", "dob": "01/01/1990"})
        self.assertIn("error", r)
        self.assertIn("YYYY-MM-DD", r["error"])

    def test_dob_ambiguous_format_rejected(self):
        tp, _ = self._make_tp_for_add()
        r = tp._execute_add_guest({"guestName": "Jane Doe", "dob": "06/05/1991"})
        self.assertIn("error", r)

    def test_dob_invalid_calendar_date(self):
        tp, _ = self._make_tp_for_add()
        r = tp._execute_add_guest({"guestName": "Jane Doe", "dob": "1990-13-01"})
        self.assertIn("error", r)

    def test_dob_future_date_rejected(self):
        tp, _ = self._make_tp_for_add()
        future = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
        r = tp._execute_add_guest({"guestName": "Jane Doe", "dob": future})
        self.assertIn("error", r)
        self.assertIn("past", r["error"])

    # --- duplicate check ---

    def test_duplicate_name_exact_case(self):
        tp, _ = self._make_tp_for_add(["Anna Smith"])
        r = tp._execute_add_guest(
            {"guestName": "Anna Smith", "dob": "1991-06-05", "confirmed": True}
        )
        self.assertIn("error", r)
        self.assertIn("already exists", r["error"])

    def test_duplicate_name_different_case(self):
        tp, _ = self._make_tp_for_add(["Anna Smith"])
        r = tp._execute_add_guest(
            {"guestName": "anna smith", "dob": "1991-06-05", "confirmed": True}
        )
        self.assertIn("error", r)
        self.assertIn("already exists", r["error"])

    def test_duplicate_name_uppercase(self):
        tp, _ = self._make_tp_for_add(["Anna Smith"])
        r = tp._execute_add_guest(
            {"guestName": "ANNA SMITH", "dob": "1991-06-05", "confirmed": True}
        )
        self.assertIn("error", r)

    # --- preview (confirmed=False) ---

    def test_preview_returned_without_confirmation(self):
        tp, gt = self._make_tp_for_add()
        r = tp._execute_add_guest({"guestName": "Jane Doe", "dob": "1990-03-15"})
        self.assertFalse(r.get("confirmed"))
        self.assertIn("preview", r)
        self.assertEqual(r["preview"]["guestName"], "Jane Doe")
        # Verify no write happened
        gt.put_item.assert_not_called()

    def test_preview_locks_loyalty_and_vip(self):
        tp, _ = self._make_tp_for_add()
        r = tp._execute_add_guest({"guestName": "Jane Doe", "dob": "1990-03-15"})
        preview = r["preview"]
        self.assertEqual(preview["loyaltyTier"], "Standard")
        self.assertFalse(preview["vipFlag"])

    # --- confirmed write ---

    def test_successful_creation(self):
        tp, gt = self._make_tp_for_add()
        r = tp._execute_add_guest(
            {"guestName": "Jane Doe", "dob": "1990-03-15", "confirmed": True}
        )
        self.assertTrue(r.get("success"))
        self.assertEqual(r["guestName"], "Jane Doe")
        gt.put_item.assert_called_once()

    def test_write_uses_conditional_expression(self):
        tp, gt = self._make_tp_for_add()
        tp._execute_add_guest(
            {"guestName": "Jane Doe", "dob": "1990-03-15", "confirmed": True}
        )
        _, kwargs = gt.put_item.call_args
        self.assertIn("ConditionExpression", kwargs)
        self.assertIn("attribute_not_exists", kwargs["ConditionExpression"])

    def test_write_does_not_set_vip(self):
        tp, gt = self._make_tp_for_add()
        tp._execute_add_guest(
            {"guestName": "Jane Doe", "dob": "1990-03-15",
             "confirmed": True, "vipFlag": True}   # caller tries to set VIP
        )
        item = gt.put_item.call_args[1]["Item"]
        self.assertFalse(item["vipFlag"])

    def test_write_does_not_set_loyalty_tier(self):
        tp, gt = self._make_tp_for_add()
        tp._execute_add_guest(
            {"guestName": "Jane Doe", "dob": "1990-03-15",
             "confirmed": True, "loyaltyTier": "Gold"}   # caller tries to set tier
        )
        item = gt.put_item.call_args[1]["Item"]
        self.assertEqual(item["loyaltyTier"], "Standard")

    def test_conditional_check_failed_at_write_time(self):
        from botocore.exceptions import ClientError
        tp, gt = self._make_tp_for_add()
        err = ClientError(
            {"Error": {"Code": "ConditionalCheckFailedException", "Message": "x"}},
            "PutItem",
        )
        gt.put_item.side_effect = err
        r = tp._execute_add_guest(
            {"guestName": "Jane Doe", "dob": "1990-03-15", "confirmed": True}
        )
        self.assertIn("error", r)
        self.assertIn("already exists", r["error"])

    def test_cancelled_confirmation(self):
        # confirmed=False → preview, no write; simulate user declining
        tp, gt = self._make_tp_for_add()
        r = tp._execute_add_guest({"guestName": "Jane Doe", "dob": "1990-03-15",
                                   "confirmed": False})
        self.assertFalse(r.get("confirmed"))
        gt.put_item.assert_not_called()


# ===========================================================================
# 5. _execute_check_reservation_status — name normalisation
# ===========================================================================

class TestReservationNameNorm(unittest.TestCase):

    def _make_res_table(self, items):
        t = MagicMock()
        t.scan.return_value = {"Items": items}
        return t

    def test_lowercase_name_resolves_reservation(self):
        gt = _make_guest_table(["Anna Smith"])
        tomorrow = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
        day_after = (datetime.date.today() + datetime.timedelta(days=2)).isoformat()
        res_item = {
            "reservationId": "RES-1001",
            "guestName": "Anna Smith",
            "roomNumber": "1205",
            "roomType": "King Deluxe",
            "checkInDate": tomorrow,
            "checkOutDate": day_after,
            "status": "Confirmed",
            "paymentStatus": "Paid",
            "balanceDue": Decimal("0.00"),
        }
        rt = self._make_res_table([res_item])
        tp = _make_tp(gt, rt)
        r = tp._execute_check_reservation_status({"guestName": "anna smith"})
        self.assertTrue(r["found"])
        self.assertIsNotNone(r["upcomingReservation"])
        json.dumps(r)   # Decimal must be converted


if __name__ == "__main__":
    unittest.main(verbosity=2)
