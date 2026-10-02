"""Outbound messages. Every message is stored first, then handed to a provider.

The SMS provider for Ghana is not chosen yet, so the default provider only logs. Adding a real one
means implementing `SmsProvider.send` and selecting it in `get_sms_provider`.
"""
import logging
from typing import Protocol

from sqlalchemy.orm import Session

from ..models import Message, MessageChannel, MessageDirection, Ride

log = logging.getLogger("aba.notify")


class SmsProvider(Protocol):
    def send(self, to_phone: str, body: str) -> str: ...


class LogSmsProvider:
    """Development provider: writes the SMS to the log instead of sending it."""

    def send(self, to_phone: str, body: str) -> str:
        log.info("SMS to %s: %s", to_phone, body)
        return "logged"


def get_sms_provider() -> SmsProvider:
    return LogSmsProvider()


def contact_phone(ride: Ride) -> str:
    """Caregivers who handle booking receive messages for the rider."""
    for c in ride.rider.caregivers:
        if c.handles_booking:
            return c.phone
    return ride.rider.phone


def send_sms(
    db: Session, ride: Ride | None, to_phone: str, body: str, *, staff_id=None, staff_name=None,
    rider_id=None,
) -> Message:
    msg = Message(
        ride_id=ride.id if ride else None,
        rider_id=rider_id or (ride.rider_id if ride else None),
        channel=MessageChannel.sms,
        direction=MessageDirection.outbound,
        to_phone=to_phone,
        body=body,
        sender_staff_id=staff_id,
        sender_name=staff_name or "Aba Transport",
    )
    db.add(msg)
    db.flush()
    try:
        msg.provider_ref = get_sms_provider().send(to_phone, body)
        msg.delivery_status = "logged" if msg.provider_ref == "logged" else "sent"
    except Exception as exc:  # a failed SMS must never undo the ride change that triggered it
        log.exception("SMS failed")
        msg.delivery_status = "failed"
        msg.provider_ref = str(exc)[:120]
    return msg
