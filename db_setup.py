"""
db_setup.py — idempotent DynamoDB table and seed-data setup.

Rules:
- Region is read from DYNAMODB_REGION (default: us-east-2). Never us-east-1.
- Tables are created only when they do not already exist. No DeleteTable calls.
- Sample records are written only when the item key is absent (condition_expression
  prevents overwriting existing guest or reservation data).
- Credentials come from environment variables set before running this script.
"""

import datetime
import os
import time
from decimal import Decimal

import boto3
from botocore.exceptions import ClientError


# ---------------------------------------------------------------------------
# Region — governed by org SCP; keep separate from Bedrock's us-east-1.
# ---------------------------------------------------------------------------
DYNAMODB_REGION = os.environ.get("DYNAMODB_REGION", "us-east-2")


def _get_dynamodb():
    return boto3.resource("dynamodb", region_name=DYNAMODB_REGION)


# ---------------------------------------------------------------------------
# Table definitions
# ---------------------------------------------------------------------------
TABLE_SCHEMAS = {
    "Hotel_Guests": {
        "KeySchema": [{"AttributeName": "guestName", "KeyType": "HASH"}],
        "AttributeDefinitions": [
            {"AttributeName": "guestName", "AttributeType": "S"}
        ],
        "BillingMode": "PAY_PER_REQUEST",
    },
    "Hotel_Reservations": {
        "KeySchema": [{"AttributeName": "reservationId", "KeyType": "HASH"}],
        "AttributeDefinitions": [
            {"AttributeName": "reservationId", "AttributeType": "S"}
        ],
        "BillingMode": "PAY_PER_REQUEST",
    },
}


def _ensure_table_exists(dynamodb, table_name: str, schema: dict) -> None:
    """Create *table_name* only if it does not already exist."""
    table = dynamodb.Table(table_name)
    try:
        # load() raises ClientError with ResourceNotFoundException when absent.
        table.load()
        print(f"  {table_name}: already exists, skipping creation.")
        return
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ResourceNotFoundException":
            raise

    print(f"  {table_name}: not found, creating...")
    dynamodb.create_table(TableName=table_name, **schema)
    # Wait until the table is in ACTIVE state before returning.
    table = dynamodb.Table(table_name)
    table.wait_until_exists()
    print(f"  {table_name}: ready.")


def _put_if_absent(table, key_name: str, key_value: str, item: dict) -> str:
    """
    Write *item* only when the key is not present.
    Returns 'written' or 'skipped'.
    """
    try:
        table.put_item(
            Item=item,
            ConditionExpression=f"attribute_not_exists({key_name})",
        )
        return "written"
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return "skipped"
        raise


# ---------------------------------------------------------------------------
# Seed data
# ---------------------------------------------------------------------------
def _seed_guests(dynamodb) -> None:
    print("\n--- Seeding Hotel_Guests ---")
    table = dynamodb.Table("Hotel_Guests")

    guests = [
        {
            "guestName": "Anna Smith",
            "dob": "1991-06-05",
            "loyaltyTier": "Gold",
            "phoneNumber": "+1-555-111-2222",
            "email": "anna.smith@example.com",
            "preferredLanguage": "en-US",
            "preferredBedType": "King",
            "preferredView": "Sea",
            "vipFlag": True,
        },
        {
            "guestName": "Mark Johnson",
            "dob": "1985-01-21",
            "loyaltyTier": "Standard",
            "phoneNumber": "+1-555-333-4444",
            "email": "mark.johnson@example.com",
            "preferredLanguage": "en-US",
            "preferredBedType": "Queen",
            "preferredView": "City",
            "vipFlag": False,
        },
    ]

    for guest in guests:
        status = _put_if_absent(table, "guestName", guest["guestName"], guest)
        print(f"  {guest['guestName']}: {status}")


def _seed_reservations(dynamodb) -> None:
    print("\n--- Seeding Hotel_Reservations ---")
    table = dynamodb.Table("Hotel_Reservations")

    today = datetime.date.today()
    tomorrow = (today + datetime.timedelta(days=1)).strftime("%Y-%m-%d")
    day_after = (today + datetime.timedelta(days=2)).strftime("%Y-%m-%d")
    next_week = (today + datetime.timedelta(days=7)).strftime("%Y-%m-%d")
    next_week_plus_two = (today + datetime.timedelta(days=9)).strftime("%Y-%m-%d")
    ten_days_ago = (today - datetime.timedelta(days=10)).strftime("%Y-%m-%d")
    seven_days_ago = (today - datetime.timedelta(days=7)).strftime("%Y-%m-%d")

    reservations = [
        {
            "reservationId": "RES-1001",
            "guestName": "Anna Smith",
            "roomNumber": "1205",
            "roomType": "King Deluxe",
            "checkInDate": tomorrow,
            "checkOutDate": day_after,
            "status": "Confirmed",
            "paymentStatus": "Paid",
            "balanceDue": Decimal("0.00"),
            "bookingChannel": "Hotel Website",
            "specialRequests": ["High floor", "Late check-out"],
            "eligibleForLateCheckout": True,
            "allowVoiceAgentChanges": True,
        },
        {
            "reservationId": "RES-2001",
            "guestName": "Mark Johnson",
            "roomNumber": "0803",
            "roomType": "Queen Standard",
            "checkInDate": next_week,
            "checkOutDate": next_week_plus_two,
            "status": "Confirmed",
            "paymentStatus": "DepositPaid",
            "balanceDue": Decimal("240.50"),
            "bookingChannel": "Booking.com",
            "specialRequests": ["Airport pickup", "Feather-free pillows"],
            "eligibleForLateCheckout": False,
            "allowVoiceAgentChanges": True,
        },
        {
            "reservationId": "RES-1999",
            "guestName": "Mark Johnson",
            "roomNumber": "0502",
            "roomType": "Queen Standard",
            "checkInDate": ten_days_ago,
            "checkOutDate": seven_days_ago,
            "status": "CheckedOut",
            "paymentStatus": "Paid",
            "balanceDue": Decimal("0.00"),
            "bookingChannel": "Hotel Website",
            "specialRequests": ["Early check-in"],
            "eligibleForLateCheckout": False,
            "allowVoiceAgentChanges": False,
        },
    ]

    for res in reservations:
        status = _put_if_absent(table, "reservationId", res["reservationId"], res)
        print(f"  {res['reservationId']} ({res['guestName']}): {status}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def setup_demo_data() -> None:
    print(f"DynamoDB region: {DYNAMODB_REGION}")
    dynamodb = _get_dynamodb()

    print("\n--- Ensuring tables exist ---")
    for table_name, schema in TABLE_SCHEMAS.items():
        _ensure_table_exists(dynamodb, table_name, schema)

    _seed_guests(dynamodb)
    _seed_reservations(dynamodb)
    print("\n--- Setup complete ---")


if __name__ == "__main__":
    setup_demo_data()
