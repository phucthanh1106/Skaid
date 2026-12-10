import secrets
import smtplib
import ssl
from email.message import EmailMessage

from app import config


# Generate a six-digit OTP, keeping leading zeros.
def generate_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


# Send an OTP using the SMTP settings 
def send_otp(email: str, code: str, subject: str) -> None:
    # Check that the backend has a relay host and sender address.
    if not config.SMTP_HOST or not config.SMTP_FROM:
        raise RuntimeError("No SMTP_HOST and SMTP_FROM found")

    # Build the email for the requested action.
    message = EmailMessage()
    message["From"] = f"Skaid <{config.SMTP_FROM}>"
    message["To"] = email
    message["Subject"] = subject
    message.set_content(f"Your verification code is {code}.")

    # Connect to the relay and enable STARTTLS if configured.
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=10) as smtp:
        if config.SMTP_STARTTLS:
            smtp.starttls(context=ssl.create_default_context())
        smtp.send_message(message)