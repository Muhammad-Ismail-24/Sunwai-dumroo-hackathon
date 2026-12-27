"""Who owns which agent, what each agent may do, and whether it may act right now."""

import re
import sqlite3
from dataclasses import dataclass
from difflib import SequenceMatcher

from .. import clock, config, db
from ..contracts import AgentProfile, AgentStatus, Envelope, Permission, Skill
from . import identity

WRITE_PERMISSION = {
    Skill.READ: Permission.WRITE_FACTS,
    Skill.PRIORITISE: Permission.WRITE_SCORE,
    Skill.RESOLVE: Permission.PROPOSE_ACTION,
}
# Plain ASCII only. Letters from other alphabets can look identical to Latin ones.
_VALID_ID = re.compile(r"[A-Za-z0-9-]{1,40}")
_VALID_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 -]{0,39}")


class Rejected(Exception):
    """The network refuses a message. The text is the reason given to the sender."""

    def __init__(self, reason: str, culprit_id: str | None = None) -> None:
        super().__init__(reason)
        self.culprit_id = culprit_id


@dataclass(frozen=True)
class Agent:
    """A registered agent as the network knows it."""
    profile: AgentProfile
    status: AgentStatus
    trials_passed: int

    @property
    def id(self) -> str:
        return self.profile.id

    @property
    def name(self) -> str:
        return self.profile.name

    @property
    def owner_id(self) -> str:
        return self.profile.owner_id


def _to_agent(row: sqlite3.Row) -> Agent:
    return Agent(
        profile=AgentProfile.model_validate_json(row["profile_json"]),
        status=AgentStatus(row["status"]),
        trials_passed=row["trials_passed"],
    )


def get_agent(agent_id: str) -> Agent | None:
    """Look up one agent."""
    row = db.connect().execute("SELECT * FROM agents WHERE id = ?", (agent_id,)).fetchone()
    return _to_agent(row) if row else None


def all_agents() -> list[Agent]:
    """Every registered agent, ordered by id."""
    return [_to_agent(row) for row in db.connect().execute("SELECT * FROM agents ORDER BY id")]


def find_signer(envelope: Envelope) -> Agent | None:
    """Find which registered agent's key really signed a message, if any."""
    for agent in all_agents():
        if identity.verify(envelope, agent.profile.public_key):
            return agent
    return None


# Owners. A human admin does these; no message can reach them.

def add_owner(owner_id: str, name: str, public_key: str, approved: bool = True) -> None:
    """Record an owner and whether the admin has approved them."""
    with db.write() as connection:
        connection.execute(
            "INSERT INTO owners (id, name, public_key, approved) VALUES (?, ?, ?, ?)",
            (owner_id, name, public_key, int(approved)),
        )


def block_owner(owner_id: str) -> None:
    """Stop an owner from registering new agents."""
    with db.write() as connection:
        connection.execute("UPDATE owners SET blocked = 1 WHERE id = ?", (owner_id,))


def clear_owner(owner_id: str) -> None:
    """The admin lets an owner register agents again. Suspended agents stay suspended."""
    with db.write() as connection:
        connection.execute("UPDATE owners SET blocked = 0 WHERE id = ?", (owner_id,))


# Registration

def _plain(name: str) -> str:
    """Reduce a name to the form in which look-alikes become equal."""
    text = name.lower().replace(" ", "").replace("-", "")
    return "".join(config.NAME_LOOKALIKE_MAP.get(letter, letter) for letter in text)


def _is_near_miss(name: str, existing: str) -> bool:
    """True if two names are almost the same, such as one with two letters swapped."""
    similarity = SequenceMatcher(None, _plain(name), _plain(existing)).ratio()
    return similarity >= config.NAME_SIMILARITY_LIMIT


def _check_owner(profile: AgentProfile) -> None:
    owner = db.connect().execute("SELECT * FROM owners WHERE id = ?", (profile.owner_id,)).fetchone()
    if owner is None or not owner["approved"]:
        raise Rejected("This owner is not approved.")
    if owner["blocked"]:
        raise Rejected("This owner is blocked because one of its agents was suspended.")
    if not identity.verify_profile(profile, owner["public_key"]):
        raise Rejected("The owner did not sign this profile.")


def check_spelling(profile: AgentProfile) -> None:
    """Refuse ids and names with characters that could mislead people or clash with our own records."""
    if not _VALID_ID.fullmatch(profile.id) or not _VALID_NAME.fullmatch(profile.name):
        raise Rejected("Names and ids may use only English letters, digits and hyphens, up to 40.")


def _check_identity_is_new(profile: AgentProfile) -> None:
    wanted = {_plain(profile.id), _plain(profile.name)}
    for agent in all_agents():
        if wanted & {_plain(agent.id), _plain(agent.name)} or _is_near_miss(profile.name, agent.name):
            raise Rejected(f"The name is too similar to {agent.name}, which already exists.")
        if agent.profile.public_key.lower() == profile.public_key.lower():
            raise Rejected("This key already belongs to another agent.")


def register(profile: AgentProfile) -> None:
    """Add an agent on probation after checking its owner, its name and its key."""
    _check_owner(profile)
    _check_identity_is_new(profile)
    if len(profile.skills) != 1:  # Trials are counted per agent, so each skill needs its own agent.
        raise Rejected("A new agent must register exactly one skill.")
    with db.write() as connection:
        connection.execute(
            "INSERT INTO agents (id, name, owner_id, profile_json, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (profile.id, profile.name, profile.owner_id, profile.model_dump_json(),
             AgentStatus.PROBATION.value, clock.now().isoformat()),
        )


# Permissions and status

def missing_permission(agent: Agent, skill: Skill) -> Permission | None:
    """The first permission an agent lacks for a kind of step, if any."""
    for permission in (Permission.READ_COMPLAINT, WRITE_PERMISSION[skill]):
        if permission not in agent.profile.permissions:
            return permission
    return None


def set_status(agent_id: str, status: AgentStatus) -> None:
    """Change what an agent may do. Clears any remembered pause."""
    with db.write() as connection:
        connection.execute(
            "UPDATE agents SET status = ?, status_before_pause = NULL WHERE id = ?",
            (status.value, agent_id),
        )


def pause(agent_id: str) -> None:
    """Pause an agent and remember its status. Suspended agents stay suspended."""
    with db.write() as connection:
        connection.execute(
            "UPDATE agents SET status_before_pause = status, status = 'paused' "
            "WHERE id = ? AND status IN ('active', 'probation')", (agent_id,),
        )


def unpause(agent_id: str) -> None:
    """Give a paused agent its earlier status back."""
    with db.write() as connection:
        connection.execute(
            "UPDATE agents SET status = status_before_pause, status_before_pause = NULL "
            "WHERE id = ? AND status = 'paused'", (agent_id,),
        )


def add_trial_pass(agent_id: str) -> int:
    """Count one more passed trial and return the new total."""
    with db.write() as connection:
        connection.execute(
            "UPDATE agents SET trials_passed = trials_passed + 1 WHERE id = ?", (agent_id,))
        row = connection.execute(
            "SELECT trials_passed FROM agents WHERE id = ?", (agent_id,)).fetchone()
        return row["trials_passed"]
