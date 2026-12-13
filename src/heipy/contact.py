"""The contact form: checks a message and forwards it by e-mail. Nothing is stored.

The form is shown only when a deployment sets `HEIPY_CONTACT_TO` and `HEIPY_SMTP_HOST`.
Mail always goes over TLS: implicit TLS on port 465, STARTTLS on any other port.
"""

from __future__ import annotations

import re
import smtplib
import ssl
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from email.message import EmailMessage

TOPICS = ("business", "research", "support")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX = {"name": 120, "email": 254, "organisation": 160, "message": 5000}
MIN_MESSAGE = 10


@dataclass(frozen=True)
class Message:
    topic: str
    name: str
    email: str
    organisation: str
    message: str


def parse(values: Mapping[str, str | None]) -> Message | None:
    """A message from the form fields, or None when a field is missing, too long or
    malformed. Single-line fields must not hold line breaks (no header injection)."""

    def get(key: str) -> str:
        return (values.get(key) or "").strip()

    msg = Message(get("topic"), get("name"), get("email"), get("organisation"), get("message"))
    single = (msg.name, msg.email, msg.organisation, msg.topic)
    if msg.topic not in TOPICS or any("\n" in v or "\r" in v for v in single):
        return None
    if not msg.name or not EMAIL.match(msg.email) or len(msg.message) < MIN_MESSAGE:
        return None
    if any(len(getattr(msg, key)) > limit for key, limit in MAX.items()):
        return None
    return msg


@dataclass(frozen=True)
class SmtpSettings:
    to: str
    host: str
    port: int = 465
    user: str | None = None
    password: str | None = None
    sender: str | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> SmtpSettings | None:
        to, host = env.get("HEIPY_CONTACT_TO", "").strip(), env.get("HEIPY_SMTP_HOST", "").strip()
        if not to or not host:
            return None
        user = env.get("HEIPY_SMTP_USER") or None
        return cls(
            to=to,
            host=host,
            port=int(env.get("HEIPY_SMTP_PORT") or 465),
            user=user,
            password=env.get("HEIPY_SMTP_PASSWORD") or None,
            sender=env.get("HEIPY_SMTP_FROM") or user or to,
        )


def email(settings: SmtpSettings, msg: Message) -> EmailMessage:
    mail = EmailMessage()
    mail["Subject"] = f"[Heipy · {msg.topic}] {msg.name}"
    mail["From"] = settings.sender or settings.to
    mail["To"] = settings.to
    mail["Reply-To"] = msg.email
    org = f"Organisation: {msg.organisation}\n" if msg.organisation else ""
    mail.set_content(
        f"Name: {msg.name}\nE-mail: {msg.email}\n{org}Topic: {msg.topic}\n\n{msg.message}\n"
    )
    return mail


def smtp_sender(settings: SmtpSettings, timeout_s: float = 15) -> Callable[[Message], None]:
    """Sends one message per call; raises on any SMTP or network error."""
    context = ssl.create_default_context()

    def send(msg: Message) -> None:
        server: smtplib.SMTP
        if settings.port == 465:
            server = smtplib.SMTP_SSL(
                settings.host, settings.port, timeout=timeout_s, context=context
            )
        else:
            server = smtplib.SMTP(settings.host, settings.port, timeout=timeout_s)
            server.starttls(context=context)
        with server:
            if settings.user and settings.password:
                server.login(settings.user, settings.password)
            server.send_message(email(settings, msg))

    return send
