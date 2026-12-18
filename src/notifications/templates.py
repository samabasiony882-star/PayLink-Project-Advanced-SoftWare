"""Message templates keyed by ``template_code`` (see ``Notification.template_code``)."""

from __future__ import annotations

from typing import Any, Dict, Tuple

PAYMENT_COMPLETED_SMS = "payment_completed_sms"
PAYMENT_COMPLETED_EMAIL = "payment_completed_email"
PAYMENT_COMPLETED_PUSH = "payment_completed_push"

# template_code -> (subject, body). Subject is only used by the Email channel.
TEMPLATES: Dict[str, Tuple[str, str]] = {
    PAYMENT_COMPLETED_SMS: (
        "",
        "PayLink: your payment {reference_number} of {total_amount} {currency} was successful.",
    ),
    PAYMENT_COMPLETED_EMAIL: (
        "Payment {reference_number} completed",
        "Hello,\n\nYour payment {reference_number} of {total_amount} {currency} "
        "was completed successfully.\n\nThank you for using PayLink.",
    ),
    PAYMENT_COMPLETED_PUSH: (
        "Payment successful",
        "{total_amount} {currency} paid (ref {reference_number}).",
    ),
}


class _SafeDict(dict):
    def __missing__(self, key: str) -> str:
        return ""


def render(template_code: str, payload: Dict[str, Any]) -> Tuple[str, str]:
    """Return ``(subject, body)``; unknown placeholders render as empty strings."""
    try:
        subject_tpl, body_tpl = TEMPLATES[template_code]
    except KeyError as exc:
        raise ValueError(f"Unknown template_code: {template_code}") from exc
    values = _SafeDict(payload)
    return subject_tpl.format_map(values), body_tpl.format_map(values)
