from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

from .config import AgentConfig


def _normalize_decimals(item: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(item)
    for key, value in normalized.items():
        if isinstance(value, Decimal):
            normalized[key] = str(value)
    return normalized


class HotelRepository:
    def __init__(self, config: AgentConfig):
        import boto3
        from boto3.dynamodb.conditions import Attr

        self._attr = Attr
        dynamodb = boto3.resource("dynamodb", region_name=config.dynamodb_region)
        self.guest_table = dynamodb.Table(config.guest_table_name)
        self.reservation_table = dynamodb.Table(config.reservation_table_name)

    def get_guest(self, guest_name: str) -> dict[str, Any]:
        response = self.guest_table.get_item(Key={"guestName": guest_name})
        item = response.get("Item")
        if not item:
            return {"found": False, "message": "Guest not found."}
        return {"found": True, **_normalize_decimals(item)}

    def get_reservations(
        self, guest_name: str, include_past_stays: bool = False
    ) -> dict[str, Any]:
        today = dt.date.today().strftime("%Y-%m-%d")
        response = self.reservation_table.scan(
            FilterExpression=self._attr("guestName").eq(guest_name)
        )
        items = [_normalize_decimals(item) for item in response.get("Items", [])]
        if not items:
            return {"found": False, "message": "No reservations found for this guest."}

        upcoming = []
        past = []
        for item in items:
            if item.get("checkOutDate", "") >= today and item.get("status") in {
                "Confirmed",
                "CheckedIn",
            }:
                upcoming.append(item)
            else:
                past.append(item)

        upcoming.sort(key=lambda item: item.get("checkInDate", "9999-99-99"))
        return {
            "found": True,
            "upcomingReservation": upcoming[0] if upcoming else None,
            "pastStays": past if include_past_stays else [],
        }

    def update_reservation(
        self,
        reservation_id: str,
        new_room_type: str | None = None,
        new_special_request: str | None = None,
    ) -> dict[str, Any]:
        update_parts = []
        expr_values: dict[str, Any] = {}
        if new_room_type:
            update_parts.append("roomType = :rt")
            expr_values[":rt"] = new_room_type
        if new_special_request:
            update_parts.append(
                "specialRequests = list_append("
                "if_not_exists(specialRequests, :empty_list), :sr)"
            )
            expr_values[":sr"] = [new_special_request]
            expr_values[":empty_list"] = []
        if not update_parts:
            return {"error": "Nothing to update."}

        self.reservation_table.update_item(
            Key={"reservationId": reservation_id},
            UpdateExpression="SET " + ", ".join(update_parts),
            ExpressionAttributeValues=expr_values,
        )
        response = self.reservation_table.get_item(Key={"reservationId": reservation_id})
        return {
            "success": True,
            "updatedReservation": _normalize_decimals(response.get("Item", {})),
        }


class InMemoryHotelRepository:
    def __init__(self) -> None:
        self.guests = {
            "Anna Smith": {
                "guestName": "Anna Smith",
                "dob": "1991-06-05",
                "loyaltyTier": "Gold",
                "preferredBedType": "King",
                "vipFlag": True,
            }
        }
        self.reservations = {
            "RES-1001": {
                "reservationId": "RES-1001",
                "guestName": "Anna Smith",
                "roomNumber": "1205",
                "roomType": "King Deluxe",
                "checkInDate": "2026-10-08",
                "checkOutDate": "2026-10-09",
                "status": "Confirmed",
                "paymentStatus": "Paid",
                "balanceDue": "0.00",
                "specialRequests": ["High floor"],
            }
        }

    def get_guest(self, guest_name: str) -> dict[str, Any]:
        item = self.guests.get(guest_name)
        return {"found": bool(item), **(item or {"message": "Guest not found."})}

    def get_reservations(
        self, guest_name: str, include_past_stays: bool = False
    ) -> dict[str, Any]:
        matches = [
            item for item in self.reservations.values() if item["guestName"] == guest_name
        ]
        return {
            "found": bool(matches),
            "upcomingReservation": matches[0] if matches else None,
            "pastStays": [] if not include_past_stays else [],
        }

    def update_reservation(
        self,
        reservation_id: str,
        new_room_type: str | None = None,
        new_special_request: str | None = None,
    ) -> dict[str, Any]:
        reservation = self.reservations.get(reservation_id)
        if not reservation:
            return {"error": "Reservation not found."}
        if new_room_type:
            reservation["roomType"] = new_room_type
        if new_special_request:
            reservation.setdefault("specialRequests", []).append(new_special_request)
        return {"success": True, "updatedReservation": reservation}

