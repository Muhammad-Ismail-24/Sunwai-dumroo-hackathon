"""A small made-up network that the trust tests can fill with agents and jobs."""

from datetime import timedelta

from sunwai import clock, db, eventlog
from sunwai.contracts import (
    AgentProfile,
    Category,
    Complaint,
    Facts,
    NetworkReply,
    Permission,
    Skill,
)
from sunwai.network import identity, jobs, registry, trust
from sunwai.network.client import NetworkClient
from sunwai.network.network import Network

ALL_PERMISSIONS = {
    Skill.READ: [Permission.READ_COMPLAINT, Permission.SEARCH_NETWORK, Permission.WRITE_FACTS],
    Skill.PRIORITISE: [Permission.READ_COMPLAINT, Permission.WRITE_SCORE],
    Skill.RESOLVE: [Permission.READ_COMPLAINT, Permission.PROPOSE_ACTION],
}
WIRE_TEXT = "There is an exposed live wire at the entrance of Lab 2. About 40 students pass it daily."
WIRE_FACTS = Facts(
    category=Category.FACILITIES, summary="Exposed live wire at Lab 2", life_or_safety_risk=True,
    property_risk=False, people_affected=40, evidence="exposed live wire",
)
FEE_TEXT = "My fee receipt shows the wrong semester. Please correct it when you can."
FEE_FACTS = Facts(
    category=Category.FEES, summary="Wrong semester on a receipt", life_or_safety_risk=False,
    property_risk=False, evidence="wrong semester",
)


class World:
    """Builds owners, agents and jobs. Agents only ever act through NetworkClient."""

    def __init__(self) -> None:
        self.network = Network()
        self.owner_keys: dict[str, str] = {}
        self.count = 0

    def owner(self, owner_id: str, approved: bool = True) -> str:
        if owner_id not in self.owner_keys:
            private, public = identity.new_keypair()
            registry.add_owner(owner_id, f"{owner_id} office", public, approved=approved)
            self.owner_keys[owner_id] = private
        return self.owner_keys[owner_id]

    def try_register(self, name: str, owner: str, skills=(Skill.READ,), permissions=None,
                     agent_id: str | None = None) -> tuple[NetworkClient, NetworkReply]:
        private, public = identity.new_keypair()
        if permissions is None:
            permissions = sorted({p for skill in skills for p in ALL_PERMISSIONS[skill]})
        profile = AgentProfile(
            id=agent_id or name.lower().replace(" ", "-"), name=name, owner_id=owner,
            skills=list(skills), permissions=permissions, description="Test agent", public_key=public,
        )
        profile = identity.sign_profile(profile, self.owner(owner))
        client = NetworkClient(self.network, profile.id, private)
        return client, client.register(profile)

    def agent(self, name: str, skill: Skill = Skill.READ, owner: str | None = None,
              founder: bool = True, permissions=None, second_skill: Skill | None = None) -> NetworkClient:
        client, reply = self.try_register(
            name, owner or f"owner-{name.lower()}", (skill,), permissions)
        assert reply.ok, reply.reason
        if second_skill:
            self._add_skill(client.agent_id, second_skill)
        if founder:
            trust.approve_founder(client.agent_id)
        return client

    def _add_skill(self, agent_id: str, skill: Skill) -> None:
        """Setup only: registration allows one skill, but some rules cover agents with more."""
        profile = registry.get_agent(agent_id).profile
        profile.skills.append(skill)
        profile.permissions.extend(p for p in ALL_PERMISSIONS[skill] if p not in profile.permissions)
        with db.write() as connection:
            connection.execute("UPDATE agents SET profile_json = ? WHERE id = ?",
                               (profile.model_dump_json(), agent_id))
        trust.start(agent_id, [skill])

    def job(self, text: str = WIRE_TEXT, truth: Facts | None = None, waiting_days: int = 0) -> str:
        """Open a job. Passing truth makes it a hidden test; otherwise it is a real complaint."""
        self.count += 1
        complaint = Complaint(id=f"C-{self.count:03}", text=text,
                              submitted_at=clock.now() - timedelta(days=waiting_days, minutes=5))
        if truth is not None:
            jobs.add_hidden_test(complaint, truth)
            return jobs.open_job(complaint.id, is_test=True)
        with db.write() as connection:
            connection.execute(
                "INSERT INTO complaints (id, text, submitted_at, last_activity_at) VALUES (?, ?, ?, ?)",
                (complaint.id, text, complaint.submitted_at.isoformat(), clock.now().isoformat()))
        return jobs.open_job(complaint.id)

    def finished_job(self, reader: NetworkClient, prioritiser: NetworkClient,
                     resolver: NetworkClient, truth: Facts | None = None) -> str:
        """Run one honest job from start to finish through signed messages."""
        from sunwai import priority
        from sunwai.contracts import Resolution

        job_id = self.job(truth=truth)
        assert reader.submit(jobs.assign_step(job_id, Skill.READ, reader.agent_id), WIRE_FACTS).ok
        for partner, skill in ((prioritiser, Skill.PRIORITISE), (resolver, Skill.RESOLVE)):
            receipt = reader.search(job_id, skill).data["receipt"]
            reply = reader.assign(job_id, skill, partner.agent_id, receipt["id"])
            assert reply.ok, reply.reason
            task = jobs.build_task(reply.data["step_id"])
            result = (priority.score(task.facts, task.waiting_days) if skill is Skill.PRIORITISE
                      else Resolution(department="Maintenance", action="Cut the power and repair it"))
            assert partner.submit(task.step_id, result).ok
        return job_id

    def rep(self, client: NetworkClient, skill: Skill = Skill.READ) -> float:
        return trust.reputation(client.agent_id, skill)

    def status(self, client: NetworkClient) -> str:
        return registry.get_agent(client.agent_id).status.value

    def step_status(self, step_id: str) -> str:
        return jobs.get_step(step_id)["status"]

    def events(self, kind: str) -> list[dict]:
        return [event for event in eventlog.recent(limit=10_000) if event["kind"] == kind]
