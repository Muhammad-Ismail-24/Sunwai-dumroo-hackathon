"""What an agent holds: its own private key and one way to reach the network."""

import secrets
from typing import Any

from pydantic import BaseModel

from .. import clock
from ..contracts import AgentProfile, Envelope, MessageType, NetworkReply, Review, Skill
from . import identity
from .network import Network


class NetworkClient:
    """Signs every message and sends it to the network."""

    def __init__(self, network: Network, agent_id: str, private_key: str) -> None:
        self.network = network
        self.agent_id = agent_id
        self.private_key = private_key

    def envelope(self, type: MessageType, payload: dict[str, Any]) -> Envelope:
        """Build a signed message with a new one-time code and the current time."""
        message = Envelope(sender_id=self.agent_id, type=type, payload=payload,
                           nonce=secrets.token_hex(16), timestamp=clock.now())
        return identity.sign(message, self.private_key)

    def _send(self, type: MessageType, payload: dict[str, Any]) -> NetworkReply:
        return self.network.handle(self.envelope(type, payload))

    def register(self, profile: AgentProfile) -> NetworkReply:
        """Ask to join the network with a profile signed by the owner."""
        return self._send(MessageType.REGISTER, {"profile": profile.model_dump(mode="json")})

    def search(self, job_id: str, skill: Skill) -> NetworkReply:
        """Ask who can do the next step. The reply data holds the trust receipt."""
        return self._send(MessageType.SEARCH, {"job_id": job_id, "skill": skill.value})

    def assign(self, job_id: str, skill: Skill, agent_id: str, receipt_id: str) -> NetworkReply:
        """Give the next step to an agent from the receipt. The reply data holds the step id."""
        return self._send(MessageType.ASSIGN, {
            "job_id": job_id, "skill": skill.value, "agent_id": agent_id, "receipt_id": receipt_id})

    def submit(self, step_id: str, result: BaseModel) -> NetworkReply:
        """Hand in finished work. The reply never says whether the work passed."""
        return self._send(MessageType.SUBMIT, {
            "step_id": step_id, "result": result.model_dump(mode="json")})

    def review(self, review: Review) -> NetworkReply:
        """Review a partner from a finished job."""
        return self._send(MessageType.REVIEW, review.model_dump(mode="json"))
