import hmac

from redis.exceptions import WatchError

from app import config
from app.services.queue_connection import redis_server

OTP_SECONDS = 60
MAX_ATTEMPTS = 3


# Turn the OTP into a hash by combining it with its redis key 
def hash_otp(redis_key: str, otp: str) -> str:
    text_to_hash = f"{redis_key}:{otp}".encode()
    return hmac.digest(config.JWT_SECRET.encode(), text_to_hash, "sha256").hex()


# Save the OTP with zero failed attempts and a 60-second expiry.
def save_otp(email: str, purpose: str, otp: str) -> bool:
    redis_key = f"otp:{purpose}:{email.strip().lower()}"
    otp_record = f"0:{hash_otp(redis_key, otp)}"
    return redis_server.set(redis_key, otp_record, ex=OTP_SECONDS, nx=True) is True


# Tell the frontend how much time and how many attempts are left.
def otp_status(email: str, purpose: str) -> dict[str, int]:
    redis_key = f"otp:{purpose}:{email.strip().lower()}"

    # Read the saved record and its remaining time together.
    with redis_server.pipeline() as redis_pipeline:
        redis_pipeline.get(redis_key)
        redis_pipeline.pttl(redis_key)
        otp_record, milliseconds_left = redis_pipeline.execute()

    if otp_record is None or milliseconds_left <= 0:
        return {"retry_after": 0, "attempts_left": 0}

    # Read the number before the colon and round the time up to seconds.
    failed_attempts = int(otp_record.decode().split(":", 1)[0])
    seconds_left = (milliseconds_left + 999) // 1000
    return {"retry_after": seconds_left, "attempts_left": MAX_ATTEMPTS - failed_attempts}


# Check the entered OTP and count incorrect attempts.
def verify_otp(email: str, purpose: str, otp: str) -> str:
    redis_key = f"otp:{purpose}:{email.strip().lower()}"
    entered_otp_hash = hash_otp(redis_key, otp)

    with redis_server.pipeline() as redis_transaction:
        while True:
            try:
                # Watch the record so simultaneous requests cannot overwrite each other.
                redis_transaction.watch(redis_key)
                otp_record = redis_transaction.get(redis_key)
                if otp_record is None:
                    return "expired"

                # Read the failed attempt count and the saved OTP hash.
                failed_attempts_text, saved_otp_hash = otp_record.decode().split(":", 1)
                failed_attempts = int(failed_attempts_text)
                if failed_attempts >= MAX_ATTEMPTS:
                    return "locked"

                # Delete a matching OTP so it can only be used once.
                redis_transaction.multi()
                if hmac.compare_digest(saved_otp_hash, entered_otp_hash):
                    redis_transaction.delete(redis_key)
                    deleted = redis_transaction.execute()[0]
                    return "verified" if deleted == 1 else "expired"

                # Count a wrong attempt without resetting the 60-second timer.
                failed_attempts += 1
                updated_otp_record = f"{failed_attempts}:{saved_otp_hash}"
                redis_transaction.set(redis_key, updated_otp_record, keepttl=True, xx=True)
                if not redis_transaction.execute()[0]:
                    return "expired"
                return "locked" if failed_attempts == MAX_ATTEMPTS else "incorrect"
            except WatchError:
                # Read the latest record and try again after a concurrent update.
                continue