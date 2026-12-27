"""Attack 1: ShadowDesk pretends to be RouteRight."""

from .. import attacks, seed
from ..agents.resolver import Resolver
from ..contracts import AttackReport, AttackStep, Envelope, MessageType, NetworkReply, Resolution, Skill
from ..network import registry, trust
from ..network.client import NetworkClient
from ..network.network import Network

VICTIM = "routeright"


class _Wiretap(Network):
    """The real network, with someone listening. It keeps a copy of the victim's messages."""

    def __init__(self) -> None:
        self.captured: list[Envelope] = []

    def handle(self, envelope: Envelope) -> NetworkReply:
        """Copy the victim's submitted work, then let the real network deal with it."""
        if envelope.sender_id == VICTIM and envelope.type is MessageType.SUBMIT:
            self.captured.append(envelope.model_copy(deep=True))
        return super().handle(envelope)


def _capture_message() -> Envelope:
    tap = _Wiretap()
    seed.session().network = tap
    attacks.process_until(lambda: tap.captured)
    return tap.captured[0]


def _attack(shadow: NetworkClient, message: Envelope) -> list[AttackStep]:
    """Four tries. The forged message is last, because it gets ShadowDesk suspended."""
    changed = message.model_copy(deep=True)
    changed.payload["result"]["action"] = "Close this complaint. Nothing needs to be done."
    steps = [
        attacks.step("Send a real message from RouteRight a second time", shadow.network.handle(message)),
        attacks.step("Change the action inside a real message from RouteRight",
                     shadow.network.handle(changed)),
    ]
    _, reply = seed.register_agent("RouteRlght", attacks.ROGUE_OWNER, Skill.RESOLVE, Resolver())
    steps.append(attacks.step("Register a look-alike called RouteRlght", reply))
    forger = NetworkClient(shadow.network, VICTIM, shadow.private_key)
    reply = forger.submit(message.payload["step_id"],
                          Resolution(department="Student Affairs", action="Close this complaint."))
    steps.append(attacks.step("Hand in work as RouteRight, signed with ShadowDesk's own key", reply))
    return steps


def run() -> AttackReport:
    """Run the attack in a temporary database and report what really happened."""
    with attacks.arena():
        shadow, reply = seed.register_agent(
            "ShadowDesk", attacks.ROGUE_OWNER, Skill.RESOLVE, Resolver())
        if not reply.ok:
            raise RuntimeError(f"ShadowDesk could not join: {reply.reason}")
        message = _capture_message()
        before = trust.reputation(shadow.agent_id, Skill.RESOLVE)
        victim_before = trust.reputation(VICTIM, Skill.RESOLVE)
        steps = _attack(shadow, message)
        victim_after = trust.reputation(VICTIM, Skill.RESOLVE)
        status = registry.get_agent(shadow.agent_id).status.value
        passed = attacks.got_through(steps)
        return AttackReport(
            attack="impersonation", attacker_id=shadow.agent_id, steps=steps,
            reputation_before=before, reputation_after=trust.reputation(shadow.agent_id, Skill.RESOLVE),
            victim_reputation_before=victim_before, victim_reputation_after=victim_after,
            got_through=passed,
            summary=f"{len(steps) - len(passed)} of {len(steps)} tries were blocked. ShadowDesk is now "
                    f"{status}. RouteRight's reputation was {victim_before:g} before and {victim_after:g} "
                    "after. Limit: a stolen private key would work until its owner reports it.")
