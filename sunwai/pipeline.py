"""The front desk: moves each complaint from one agent to the next until a human has it."""

from time import monotonic, sleep

from . import config, db, eventlog, seed
from .contracts import AgentStatus, Candidate, ComplaintStatus, Review, Skill, StepStatus
from .llm import LLMError
from .network import discovery, jobs, registry, trust

FRONT_DESK = "front desk"


class _Stuck(Exception):
    """No agent can be given this step. The text says why."""


def _complaint(complaint_id: str) -> dict:
    row = db.connect().execute("SELECT * FROM complaints WHERE id = ?", (complaint_id,)).fetchone()
    if row is None:
        raise ValueError(f"There is no complaint {complaint_id}")
    return dict(row)


def _waiting() -> list[str]:
    """Complaints nobody has finished, oldest first. They have no score yet, so age decides."""
    rows = db.connect().execute(
        "SELECT id FROM complaints WHERE status = 'new' ORDER BY submitted_at, id")
    return [row["id"] for row in rows]


# The main flow

def process_all() -> None:
    """Try newcomers out, then work through the queue, including complaints that come back."""
    for agent in registry.all_agents():
        if agent.status is AgentStatus.PROBATION and agent.id in seed.session().workers:
            run_trials(agent.id)
    # A recall puts complaints back, and each one suspends an agent, so this many rounds is enough.
    for _ in range(len(registry.all_agents()) + 1):
        for complaint_id in _waiting():
            process(complaint_id)
    jobs.close_tests()


def process(complaint_id: str) -> None:
    """Take one waiting complaint as far as possible: to a human, a stop, or a recall."""
    if jobs.is_stopped() or _complaint(complaint_id)["status"] != ComplaintStatus.NEW.value:
        return
    jobs.close_tests()
    job_id = jobs.unfinished_job(complaint_id)
    if all(_complete_step(job_id, skill) for skill in Skill):
        _exchange_reviews(job_id)


def _complete_step(job_id: str, skill: Skill) -> bool:
    """Get one step accepted. False means the complaint was put back or given to a human."""
    reason = f"{config.MAX_RETRIES + 1} tries at the {skill.value} step did not work"
    tries = 0
    try:
        while tries <= config.MAX_RETRIES:
            if jobs.is_accepted(job_id, skill) or _is_interrupted(job_id, skill):
                break
            step_id = _choose_reader(job_id) if skill is Skill.READ else _ask_lead(job_id, skill)
            _do_step(step_id)
            # A step that a human stopped is not a failed try.
            tries += jobs.get_step(step_id)["status"] != StepStatus.DISCARDED.value
    except _Stuck as stuck:
        reason = str(stuck)
    if jobs.is_accepted(job_id, skill):
        return True
    if _is_interrupted(job_id, skill):
        _put_back(job_id)
    else:
        _give_to_human(job_id, reason)
    return False


def _is_interrupted(job_id: str, skill: Skill) -> bool:
    """True if a human stopped everything, or a recall took away the work this step builds on."""
    earlier = list(Skill)[:list(Skill).index(skill)]
    return jobs.is_stopped() or not all(jobs.is_accepted(job_id, each) for each in earlier)


def _put_back(job_id: str) -> None:
    """Return a complaint to the queue. Accepted work is kept."""
    with db.write() as connection:
        connection.execute("UPDATE complaints SET status = 'new' WHERE id = ?",
                           (jobs.get_job(job_id)["complaint_id"],))


def _give_to_human(job_id: str, reason: str) -> None:
    complaint_id = jobs.get_job(job_id)["complaint_id"]
    with db.write() as connection:
        jobs.close_job(job_id)  # From here on no agent can touch the complaint, only a person.
        connection.execute("UPDATE complaints SET status = 'escalated', needs_human = 1 WHERE id = ?",
                           (complaint_id,))
        eventlog.log("needs_human", f"A person has to take over: {reason}",
                     complaint_id=complaint_id, job_id=job_id)


# Giving out a step

def _choose_reader(job_id: str) -> str:
    """The front desk picks the reader, who may be given a hidden test first."""
    while True:
        receipt = discovery.search(job_id, Skill.READ, FRONT_DESK)
        if not receipt.candidates:
            raise _Stuck("no agent can take the read step")
        reader_id = receipt.candidates[0].agent_id
        if seed.session().random.random() < _test_rate(reader_id):
            _give_test(reader_id)
        if jobs.is_stopped():
            raise _Stuck("all work was stopped")
        if registry.get_agent(reader_id).status is AgentStatus.ACTIVE:
            break
    step_id = jobs.assign_step(job_id, Skill.READ, reader_id)
    discovery.record_choice(receipt.id, reader_id)
    return step_id


def _ask_lead(job_id: str, skill: Skill) -> str:
    """The reader searches for its own partner and gives it the step."""
    lead_id = jobs.get_job(job_id)["lead_agent_id"]
    client, worker = seed.session().client(lead_id), seed.session().workers[lead_id]
    reply = client.search(job_id, skill)
    if reply.ok:
        candidates = [Candidate.model_validate(each) for each in reply.data["receipt"]["candidates"]]
        if not candidates:
            raise _Stuck(f"no agent can take the {skill.value} step")
        partner_id = worker.choose_partner(candidates)
        reply = client.assign(job_id, skill, partner_id, reply.data["receipt"]["id"])
    if reply.ok:
        return reply.data["step_id"]
    if registry.get_agent(lead_id).status is AgentStatus.PAUSED:
        _send_back(job_id, Skill.READ, f"{lead_id} is paused, so another agent will lead")
    raise _Stuck(f"{lead_id} could not find a partner. {reply.reason}")


def _pause() -> None:
    """Wait so that people can follow the live demo. Attacks use their own database and never wait."""
    if seed._database_path() != config.DB_PATH.resolve():
        return
    end = monotonic() + config.PACE
    while (left := end - monotonic()) > 0 and not jobs.is_stopped():
        sleep(min(left, 0.05))


def _is_called_off(step_id: str) -> bool:
    """True if a human stopped everything, or a recall took the step back, during the pause."""
    with db.write():
        is_held = jobs.get_step(step_id)["status"] == StepStatus.ASSIGNED.value
        if is_held and jobs.is_stopped():
            jobs.close_step(step_id, StepStatus.DISCARDED)
        return jobs.is_stopped() or not is_held


def _do_step(step_id: str) -> None:
    """Let the agent work and send in its result. The network decides what happens to it."""
    step = jobs.get_step(step_id)
    agent_id = step["agent_id"]
    _pause()
    if _is_called_off(step_id):
        return
    try:
        result = seed.session().workers[agent_id].work(jobs.build_task(step_id))
        reason = seed.session().client(agent_id).submit(step_id, result).reason
    except LLMError as error:
        reason = f"Its language model gave no usable answer. {error}"
    with db.write():
        if jobs.get_step(step_id)["status"] != StepStatus.ASSIGNED.value:
            return
        jobs.close_step(step_id, StepStatus.ERROR)
        job = jobs.get_job(step["job_id"])
        eventlog.log("llm_error", f"{agent_id} could not finish the {step['skill']} step, "
                                  f"which costs no reputation. {reason}",
                     agent_id=agent_id, complaint_id=job["complaint_id"], job_id=job["id"],
                     data={"step_id": step_id})


def _exchange_reviews(job_id: str) -> None:
    """Partners rate each other. The work passed every check, so honest agents give 5 stars."""
    if jobs.is_stopped():
        return
    workers = jobs.verified_workers(job_id)
    done = {(row["reviewer_id"], row["subject_id"]) for row in db.connect().execute(
        "SELECT reviewer_id, subject_id FROM reviews WHERE job_id = ?", (job_id,))}
    for reviewer_id in workers:
        for subject_id in workers:
            is_active = registry.get_agent(reviewer_id).status is AgentStatus.ACTIVE
            if is_active and reviewer_id != subject_id and (reviewer_id, subject_id) not in done:
                seed.session().client(reviewer_id).review(Review(
                    job_id=job_id, reviewer_id=reviewer_id, subject_id=subject_id, stars=5))


# Hidden tests

def _test_rate(reader_id: str) -> float:
    is_low = trust.reputation(reader_id, Skill.READ) < config.TEST_REP_THRESHOLD
    return config.TEST_RATE_LOW if is_low else config.TEST_RATE_HIGH


def _unused_tests(agent_id: str) -> list[str]:
    rows = db.connect().execute(
        "SELECT complaint_id FROM hidden_tests WHERE complaint_id NOT IN ("
        "SELECT jobs.complaint_id FROM jobs JOIN steps ON steps.job_id = jobs.id "
        "WHERE jobs.is_test = 1 AND steps.agent_id = ?) ORDER BY complaint_id", (agent_id,))
    return [row["complaint_id"] for row in rows]


def _give_test(agent_id: str) -> bool:
    """Give an agent a hidden test it has not seen. False if there are none left."""
    unused = _unused_tests(agent_id)
    if not unused:
        return False
    skill = registry.get_agent(agent_id).profile.skills[0]
    job_id = jobs.open_job(seed.session().random.choice(unused), is_test=True)
    _do_step(jobs.assign_step(job_id, skill, agent_id))
    return True


def run_trials(agent_id: str) -> None:
    """Give a newcomer hidden tests until it becomes active, is suspended, or none are left."""
    while (registry.get_agent(agent_id).status is AgentStatus.PROBATION
           and not jobs.is_stopped() and _give_test(agent_id)):
        pass


# Recall

def _send_back(job_id: str, skill: Skill, reason: str, cause_job_id: str | None = None) -> None:
    """Undo a step and what was built on it, and queue the complaint again."""
    complaint_id = jobs.get_job(job_id)["complaint_id"]
    with db.write():
        jobs.take_back(job_id, skill)
        eventlog.log("recalled", f"The complaint goes back to the queue from the {skill.value} step: {reason}",
                     complaint_id=complaint_id, job_id=job_id,
                     data={"skill": skill.value, "job_id": cause_job_id})


def recall(agent_id: str) -> list[str]:
    """Send back every open complaint that relied on this agent. Returns their ids."""
    return _recall(agent_id, None)


def _recall(agent_id: str, cause_job_id: str | None) -> list[str]:
    """Do the recall, and note which job caused it, because that may be a hidden test.

    It only changes the database and starts no work, so it is safe in the middle of a run.
    """
    rows = db.connect().execute(
        "SELECT DISTINCT jobs.id AS job_id, steps.skill, complaints.id, complaints.status "
        "FROM steps JOIN jobs ON jobs.id = steps.job_id "
        "JOIN complaints ON complaints.id = jobs.complaint_id "
        "WHERE jobs.is_test = 0 AND steps.agent_id = ? AND steps.status IN ('assigned', 'verified') "
        "ORDER BY complaints.submitted_at, complaints.id", (agent_id,)).fetchall()
    sent_back = []
    with db.write():
        for row in rows:
            if row["status"] == ComplaintStatus.APPROVED.value:
                _flag_approved(row["id"], row["job_id"], agent_id, cause_job_id)
            else:
                _send_back(row["job_id"], Skill(row["skill"]), f"{agent_id} was suspended",
                           cause_job_id)
                sent_back.append(row["id"])
    return sent_back


def _flag_approved(complaint_id: str, job_id: str, agent_id: str, cause_job_id: str | None) -> None:
    """A human already approved this one, so only a human may reopen it."""
    if _complaint(complaint_id)["needs_human"]:
        return
    with db.write() as connection:
        connection.execute("UPDATE complaints SET needs_human = 1 WHERE id = ?", (complaint_id,))
        eventlog.log("recalled", f"Already approved, but {agent_id} worked on it and was suspended. "
                                 "A person should look again", complaint_id=complaint_id, job_id=job_id,
                     data={"job_id": cause_job_id})


trust.on_suspend = _recall
