"""Keys, signatures, and the checks that stop old or repeated messages."""

import hashlib
import json
import sqlite3
from datetime import datetime

from nacl.exceptions import BadSignatureError
from nacl.signing import SigningKey, VerifyKey
from pydantic import BaseModel

from .. import clock, config, db
from ..contracts import AgentProfile, Envelope


def new_keypair() -> tuple[str, str]:
    """Create a private and a public key, both as hex text."""
    key = SigningKey.generate()
    return key.encode().hex(), key.verify_key.encode().hex()


def _signed_bytes(model: BaseModel, signature_field: str) -> bytes:
    """The exact bytes a signature covers: every field except the signature itself."""
    content = model.model_dump(mode="json", exclude={signature_field})
    return json.dumps(content, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sign(message: bytes, private_key: str) -> str:
    return SigningKey(bytes.fromhex(private_key)).sign(message).signature.hex()


def _matches(message: bytes, signature: str, public_key: str) -> bool:
    try:
        VerifyKey(bytes.fromhex(public_key)).verify(message, bytes.fromhex(signature))
    except (BadSignatureError, ValueError):  # ValueError: not hex, or the wrong length.
        return False
    return True


def sign(envelope: Envelope, private_key: str) -> Envelope:
    """Return a copy of the message signed with the sender's private key."""
    signature = _sign(_signed_bytes(envelope, "signature"), private_key)
    return envelope.model_copy(update={"signature": signature})


def verify(envelope: Envelope, public_key: str) -> bool:
    """Check that this exact message was signed by the holder of this key."""
    return _matches(_signed_bytes(envelope, "signature"), envelope.signature, public_key)


def sign_profile(profile: AgentProfile, owner_private_key: str) -> AgentProfile:
    """Return a copy of the profile signed by the agent's owner."""
    signature = _sign(_signed_bytes(profile, "owner_signature"), owner_private_key)
    return profile.model_copy(update={"owner_signature": signature})


def verify_profile(profile: AgentProfile, owner_public_key: str) -> bool:
    """Check that the owner signed exactly this profile."""
    return _matches(_signed_bytes(profile, "owner_signature"), profile.owner_signature, owner_public_key)


def is_readable(envelope: Envelope) -> bool:
    """Check that a message is plain data that can be stored, before anything else touches it."""
    try:
        envelope.model_dump_json()
    except ValueError:
        return False
    return True


def is_fresh(timestamp: datetime) -> bool:
    """Check that a message is at most MESSAGE_MAX_AGE seconds from now, in either direction."""
    if timestamp.tzinfo is None:
        return False
    return abs((clock.now() - timestamp).total_seconds()) <= config.MESSAGE_MAX_AGE


def use_nonce(sender_id: str, nonce: str) -> bool:
    """Record a one-time code. Returns False if this sender already used it."""
    try:
        with db.write() as connection:
            connection.execute(
                "INSERT INTO nonces (sender_id, nonce, seen_at) VALUES (?, ?, ?)",
                (sender_id, nonce, clock.now().isoformat()),
            )
    except sqlite3.IntegrityError:
        return False
    return True


def first_time_forged(culprit_id: str, envelope: Envelope) -> bool:
    """Record a forged message, so that replaying it cannot punish the culprit twice.

    Agent ids cannot contain a colon, so these rows never mix with an agent's own nonces.
    """
    digest = hashlib.sha256(_signed_bytes(envelope, "signature")).hexdigest()
    return use_nonce(f"forged-by:{culprit_id}", digest)
