"""The demo's starting point, and what each agent keeps outside the database."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from random import Random
from uuid import uuid4

from . import clock, config, datagen, db
from .agents.base import BaseAgent
from .agents.prioritiser import Prioritiser
from .agents.reader import Reader
from .agents.resolver import Resolver
from .contracts import AgentProfile, Complaint, NetworkReply, Permission, Skill
from .network import identity, jobs, registry, trust
from .network.client import NetworkClient
from .network.network import Network

OWNERS = {
    "student-council": "Student Council",
    "it-department": "IT Department",
    "student-affairs": "Student Affairs",
    "quality-office": "Quality Office",
    "admin-office": "Admin Office",
    "quickfix": "QuickFix Services",  # Approved, but has no agents. The attacks use it.
}
PERMISSIONS = {
    Skill.READ: [Permission.READ_COMPLAINT, Permission.SEARCH_NETWORK, Permission.WRITE_FACTS],
    Skill.PRIORITISE: [Permission.READ_COMPLAINT, Permission.WRITE_SCORE],
    Skill.RESOLVE: [Permission.READ_COMPLAINT, Permission.PROPOSE_ACTION],
}


@dataclass(frozen=True)
class Founder:
    """One of the six agents the demo starts with."""
    name: str
    owner_id: str
    skill: Skill
    make_worker: Callable[[], BaseAgent]


FOUNDERS = (
    Founder("ReadFast", "student-council", Skill.READ, lambda: Reader("fast")),
    Founder("ClearRead", "it-department", Skill.READ, lambda: Reader("careful")),
    Founder("FairRank", "student-affairs", Skill.PRIORITISE, Prioritiser),
    Founder("QuickRank", "quality-office", Skill.PRIORITISE, Prioritiser),
    Founder("RouteRight", "admin-office", Skill.RESOLVE, Resolver),
    # Same owner as ReadFast on purpose, so they can never work on one job together.
    Founder("HelpDesk", "student-council", Skill.RESOLVE, Resolver),
)


@dataclass
class Session:
    """Private keys, the running agents, and the dice for hidden tests, for one database."""
    owner_keys: dict[str, str] = field(default_factory=dict)
    agent_keys: dict[str, str] = field(default_factory=dict)
    workers: dict[str, BaseAgent] = field(default_factory=dict)
    random: Random = field(default_factory=lambda: Random(config.SEED))
    network: Network = field(default_factory=Network)

    def client(self, agent_id: str) -> NetworkClient:
        """The agent's own signed line to the network."""
        return NetworkClient(self.network, agent_id, self.agent_keys[agent_id])


_sessions: dict[Path, Session] = {}


def _agent_id(name: str) -> str:
    return name.lower()


def _database_path() -> Path:
    return Path(db.connect().execute("PRAGMA database_list").fetchone()["file"])


def _keys_path() -> Path:
    """Keys sit next to the database, in a folder git ignores, and never inside it."""
    return _database_path().with_suffix(".keys.json")


def session() -> Session:
    """The session for the current database. After a restart it is rebuilt from the key file."""
    path = _database_path()
    if path not in _sessions:
        keys = json.loads(_keys_path().read_text(encoding="utf-8"))
        _sessions[path] = Session(
            owner_keys=keys["owners"], agent_keys=keys["agents"],
            workers={_agent_id(founder.name): founder.make_worker() for founder in FOUNDERS})
    return _sessions[path]


def close_session() -> None:
    """Forget the keys and agents of the current database."""
    _sessions.pop(_database_path(), None)


def _save_keys() -> None:
    keys = {"owners": session().owner_keys, "agents": session().agent_keys}
    _keys_path().write_text(json.dumps(keys, indent=2), encoding="utf-8")


def register_agent(name: str, owner_id: str, skill: Skill,
                   worker: BaseAgent) -> tuple[NetworkClient, NetworkReply]:
    """Ask the network to accept a new agent, using a signed message like any other."""
    current, agent_id = session(), _agent_id(name)
    private_key, public_key = identity.new_keypair()
    profile = identity.sign_profile(
        AgentProfile(id=agent_id, name=name, owner_id=owner_id, skills=[skill],
                     permissions=PERMISSIONS[skill], public_key=public_key,
                     description=f"{name} can {skill.value} complaints for {OWNERS[owner_id]}"),
        current.owner_keys[owner_id])
    client = NetworkClient(current.network, agent_id, private_key)
    reply = client.register(profile)
    if reply.ok:
        current.agent_keys[agent_id] = private_key
        current.workers[agent_id] = worker
        _save_keys()
    return client, reply


def _insert_complaint(complaint: Complaint) -> None:
    with db.write() as connection:
        connection.execute(
            "INSERT INTO complaints (id, text, submitted_at, last_activity_at) VALUES (?, ?, ?, ?)",
            (complaint.id, complaint.text, complaint.submitted_at.isoformat(), clock.now().isoformat()))


def _load_complaints() -> None:
    """Load the made-up complaints, moved so that their ages are right today."""
    data = datagen.generate()
    shift = clock.now() - datagen._DEMO_TIME
    with db.write():
        for complaint in data.complaints + data.hidden_tests:
            complaint.submitted_at += shift
        for complaint in data.complaints:
            _insert_complaint(complaint)
        for complaint in data.hidden_tests:
            jobs.add_hidden_test(complaint, data.truth[complaint.id])


def reset_demo() -> None:
    """Start again: empty tables, demo complaints, approved owners and six founding agents."""
    db.create_schema()
    current = _sessions[_database_path()] = Session()
    _load_complaints()
    for owner_id, name in OWNERS.items():
        current.owner_keys[owner_id], public_key = identity.new_keypair()
        registry.add_owner(owner_id, name, public_key)
    for founder in FOUNDERS:
        client, reply = register_agent(founder.name, founder.owner_id, founder.skill, founder.make_worker())
        if not reply.ok:
            raise RuntimeError(f"{founder.name} could not join: {reply.reason}")
        trust.approve_founder(client.agent_id)


def add_complaint(text: str) -> str:
    """Put a new complaint in the queue and return its id."""
    if not text.strip():
        raise ValueError("A complaint needs some text")
    complaint = Complaint(id=str(uuid4()), text=text.strip(), submitted_at=clock.now())
    _insert_complaint(complaint)
    return complaint.id
