"""The single entry point. Every message is checked here before anything happens."""

from typing import Any

from pydantic import BaseModel, ValidationError

from .. import db, eventlog
from ..contracts import (
    AgentProfile,
    AgentStatus,
    CheckResult,
    Envelope,
    Facts,
    MessageType,
    Model,
    NetworkReply,
    Permission,
    PriorityResult,
    Resolution,
    Review,
    Skill,
    StepStatus,
    Task,
)
from . import discovery, identity, jobs, registry, trust, verify
from .registry import Agent, Rejected

_RESULT_MODEL = {Skill.READ: Facts, Skill.PRIORITISE: PriorityResult, Skill.RESOLVE: Resolution}


class _Register(Model):
    profile: AgentProfile


class _Search(Model):
    job_id: str
    skill: Skill


class _Assign(_Search):
    agent_id: str
    receipt_id: str


class _Submit(Model):
    step_id: str
    result: dict[str, Any]


class Network:
    """The trust network. Agents reach it only through signed envelopes."""

    def handle(self, envelope: Envelope) -> NetworkReply:
        """Check who sent a message, then act on it. Every refusal is logged with its reason."""
        if not identity.is_readable(envelope):
            reason = "The message cannot be read."
            eventlog.log("rejected_message", reason)
            return NetworkReply(ok=False, reason=reason)
        known_sender = None  # Set only when we are sure who sent this message.
        try:
            self._check_signature(envelope)
            self._check_not_repeated(envelope)
            known_sender = envelope.sender_id
            with db.write():
                reply = self._act(envelope)
        except Rejected as refusal:
            reply = NetworkReply(ok=False, reason=str(refusal))
            known_sender = refusal.culprit_id or known_sender
        except ValidationError:
            reply = NetworkReply(ok=False, reason="The message does not have the right shape.")
        if not reply.ok:
            self._log_rejection(envelope, reply.reason, known_sender)
        return reply

    # Identity checks 1 to 6, in the order given in docs/04_RULES.md

    def _check_signature(self, envelope: Envelope) -> None:
        """Checks 1 and 2: the sender is registered and its own key signed this message."""
        sender = registry.get_agent(envelope.sender_id)
        if envelope.type is MessageType.REGISTER:
            if sender:
                raise Rejected(f"{envelope.sender_id} is already registered.")
            profile = _Register.model_validate(envelope.payload).profile
            if profile.id != envelope.sender_id:
                raise Rejected("An agent can only register itself.")
            registry.check_spelling(profile)
            public_key = profile.public_key
        elif sender is None:
            raise Rejected("The sender is not registered.")
        else:
            public_key = sender.profile.public_key
        if not identity.verify(envelope, public_key):
            self._reject_forgery(envelope)

    def _reject_forgery(self, envelope: Envelope) -> None:
        """Find who really signed the message and punish only that agent."""
        claimed = envelope.sender_id
        culprit = registry.find_signer(envelope)
        if culprit is None:
            raise Rejected(f"The signature does not match {claimed}. The real sender is unknown, "
                           "so nobody is punished.")
        if identity.first_time_forged(culprit.id, envelope):
            trust.punish_dishonesty(culprit.id, f"Signed a message pretending to be {claimed}")
        raise Rejected(f"The signature does not match {claimed}. "
                       f"The key shows it came from {culprit.name}.", culprit_id=culprit.id)

    def _check_not_repeated(self, envelope: Envelope) -> None:
        """Checks 3 and 4. They come after the signature, so a forger cannot use up nonces."""
        if not identity.is_fresh(envelope.timestamp):
            raise Rejected("The message is too old, or its time is wrong.")
        if not identity.use_nonce(envelope.sender_id, envelope.nonce):
            raise Rejected("This message was already used. It is a repeat of an earlier one.")

    def _act(self, envelope: Envelope) -> NetworkReply:
        """Check 5, then the handler for this type, which does check 6 (permission and step)."""
        if envelope.type is MessageType.REGISTER:
            return self._register(_Register.model_validate(envelope.payload).profile)
        sender = registry.get_agent(envelope.sender_id)
        if sender.status in (AgentStatus.SUSPENDED, AgentStatus.PAUSED):
            raise Rejected(f"{sender.name} is {sender.status.value}.")
        if envelope.type is MessageType.SEARCH:
            return self._search(sender, _Search.model_validate(envelope.payload))
        if envelope.type is MessageType.ASSIGN:
            return self._assign(sender, _Assign.model_validate(envelope.payload))
        if envelope.type is MessageType.SUBMIT:
            return self._submit(sender, _Submit.model_validate(envelope.payload))
        return self._review(sender, Review.model_validate(envelope.payload))

    # One handler per message type. Each runs inside one transaction.

    def _register(self, profile: AgentProfile) -> NetworkReply:
        registry.register(profile)
        trust.start(profile.id, profile.skills)
        eventlog.log("registered", f"{profile.name} joined, owned by {profile.owner_id}",
                     agent_id=profile.id)
        return NetworkReply(ok=True, reason="Registered.", data={"agent_id": profile.id})

    def _check_lead(self, sender: Agent, job_id: str, skill: Skill) -> None:
        if Permission.SEARCH_NETWORK not in sender.profile.permissions:
            raise Rejected("You do not have the permission 'search_network'.")
        if jobs.is_stopped():
            raise Rejected("All work is stopped by a human.")
        if not jobs.is_leading(job_id, sender.id):
            raise Rejected("You are not leading an open job with this id.")
        if skill is Skill.READ:
            raise Rejected("Only the front desk chooses a reader.")

    def _search(self, sender: Agent, request: _Search) -> NetworkReply:
        self._check_lead(sender, request.job_id, request.skill)
        receipt = discovery.search(request.job_id, request.skill, requested_by=sender.name)
        return NetworkReply(ok=True, reason=f"{len(receipt.candidates)} agents can do this step.",
                            data={"receipt": receipt.model_dump(mode="json")})

    def _assign(self, sender: Agent, request: _Assign) -> NetworkReply:
        self._check_lead(sender, request.job_id, request.skill)
        receipt = discovery.get_receipt(request.receipt_id)
        if receipt is None or (receipt.job_id, receipt.skill, receipt.requested_by) != (
                request.job_id, request.skill, sender.name):
            raise Rejected("This receipt is not for this step.")
        if receipt.chosen_id:
            raise Rejected("This receipt was already used.")
        if request.agent_id not in [candidate.agent_id for candidate in receipt.candidates]:
            raise Rejected("This agent is not a candidate on the receipt.")
        step_id = jobs.assign_step(request.job_id, request.skill, request.agent_id)
        discovery.record_choice(receipt.id, request.agent_id)
        return NetworkReply(ok=True, reason="Assigned.", data={"step_id": step_id})

    def _submit(self, sender: Agent, request: _Submit) -> NetworkReply:
        step = jobs.get_step(request.step_id)
        if step is None or step["agent_id"] != sender.id:
            raise Rejected("You do not hold a step with this id.")
        skill = Skill(step["skill"])
        missing = registry.missing_permission(sender, skill)
        if missing:
            raise Rejected(f"You do not have the permission '{missing.value}'.")
        if step["status"] == StepStatus.DISCARDED.value:  # Pressing STOP discards every open step.
            return NetworkReply(ok=False, reason="A human stopped all work. The result was discarded.")
        if step["status"] != StepStatus.ASSIGNED.value:
            raise Rejected("This step is already closed.")
        if jobs.is_stopped():  # Given out just as STOP was pressed.
            jobs.close_step(step["id"], StepStatus.DISCARDED)
            return NetworkReply(ok=False, reason="A human stopped all work. The result was discarded.")
        result = _RESULT_MODEL[skill].model_validate(request.result)
        self._judge(sender, jobs.build_task(step["id"]), result)
        # The same words for a pass, a fail, a real complaint and a hidden test.
        return NetworkReply(ok=True, reason="Result received.")

    def _judge(self, sender: Agent, task: Task, result: BaseModel) -> None:
        """Check the work, save it, and settle the reputation."""
        job = jobs.get_job(task.job_id)
        check = self._check_work(task, result, jobs.known_answer(job))
        where = {"agent_id": sender.id, "complaint_id": job["complaint_id"], "job_id": task.job_id,
                 "data": {"step_id": task.step_id, "skill": task.skill.value}}
        eventlog.log("submitted", f"{sender.name} handed in the {task.skill.value} step", **where)
        status = StepStatus.VERIFIED if check.passed else StepStatus.REJECTED
        jobs.close_step(task.step_id, status, result, check)
        eventlog.log("verified" if check.passed else "failed_check",
                     f"{sender.name}, {task.skill.value} step: {check.reason}", **where)
        if check.passed:
            jobs.save_accepted(task, result, check.needs_human)
            if check.needs_human and not job["is_test"]:
                eventlog.log("needs_human", "The complaint may involve danger, so a person must look at it",
                             **where)
        trust.settle_check(sender.id, task.skill, check.passed, check.full_proof, bool(job["is_test"]),
                           task.job_id, check.reason)

    def _check_work(self, task: Task, result: BaseModel, truth: Facts | None) -> CheckResult:
        if isinstance(result, Facts):
            return verify.check_facts(task.complaint, result, truth)
        if isinstance(result, PriorityResult):
            return verify.check_priority(task.facts, task.waiting_days, result)
        return verify.check_resolution(task.facts, result)

    def _review(self, sender: Agent, review: Review) -> NetworkReply:
        if review.reviewer_id != sender.id:
            raise Rejected("You can only post reviews in your own name.")
        return trust.record_review(review)

    def _job_of(self, envelope: Envelope) -> str | None:
        """The real job a refused message was about, so the dashboard can hide it if it is a test."""
        step_id, job_id = envelope.payload.get("step_id"), envelope.payload.get("job_id")
        step = jobs.get_step(step_id) if isinstance(step_id, str) else None
        job = jobs.get_job(job_id) if isinstance(job_id, str) else None
        return step["job_id"] if step else job["id"] if job else None

    def _log_rejection(self, envelope: Envelope, reason: str, known_sender: str | None) -> None:
        """Name an agent only when we are sure it sent the message."""
        eventlog.log("rejected_message", reason, agent_id=known_sender, job_id=self._job_of(envelope),
                     data={"claimed_sender": envelope.sender_id, "type": envelope.type.value})
