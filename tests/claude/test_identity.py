"""Who sent this message? Attacks on signatures, replays, timestamps and registration."""

from datetime import timedelta

import pytest

from trust_world import WIRE_FACTS
from sunwai import clock, db
from sunwai.contracts import AgentProfile, MessageType, Skill
from sunwai.network import identity, jobs, registry, trust
from sunwai.network.client import NetworkClient


@pytest.fixture
def victim(world):
    return world.agent("RouteRight", Skill.RESOLVE)


@pytest.fixture
def attacker(world):
    return world.agent("ShadowDesk", Skill.RESOLVE, owner="quickfix")


def nonce_count(agent_id: str) -> int:
    return db.connect().execute(
        "SELECT COUNT(*) FROM nonces WHERE sender_id = ?", (agent_id,)).fetchone()[0]


def test_signature_covers_every_other_field() -> None:
    private, public = identity.new_keypair()
    client = NetworkClient(None, "a", private)
    message = client.envelope(MessageType.SEARCH, {"job_id": "j", "skill": "read"})
    assert identity.verify(message, public)
    for change in ({"sender_id": "b"}, {"type": MessageType.ASSIGN}, {"payload": {}},
                   {"nonce": "x"}, {"timestamp": message.timestamp + timedelta(seconds=1)}):
        assert not identity.verify(message.model_copy(update=change), public)


@pytest.mark.parametrize("signature", ["", "zz", "ab", "00" * 64, "é"])
def test_malformed_signature_is_simply_invalid(signature: str) -> None:
    private, public = identity.new_keypair()
    message = NetworkClient(None, "a", private).envelope(MessageType.SEARCH, {})
    assert not identity.verify(message.model_copy(update={"signature": signature}), public)
    assert not identity.verify(message, "not a key")


def test_forged_message_punishes_the_real_sender_and_never_the_victim(world, victim, attacker) -> None:
    before = world.rep(victim, Skill.RESOLVE)
    forger = NetworkClient(world.network, victim.agent_id, attacker.private_key)
    reply = forger.submit("any-step", WIRE_FACTS)
    assert not reply.ok and "ShadowDesk" in reply.reason
    assert world.rep(victim, Skill.RESOLVE) == before and world.status(victim) == "active"
    assert world.rep(attacker, Skill.RESOLVE) == before - 40
    assert world.status(attacker) == "suspended"
    event = world.events("rejected_message")[-1]
    assert event["agent_id"] == attacker.agent_id
    assert event["data"]["claimed_sender"] == victim.agent_id


def test_one_forged_message_is_punished_once_even_if_replayed(world, victim) -> None:
    attacker = world.agent("ShadowDesk", Skill.RESOLVE)
    trust.apply(attacker.agent_id, Skill.RESOLVE, 50, "Setup")
    forged = NetworkClient(None, victim.agent_id, attacker.private_key).envelope(MessageType.SEARCH, {})
    world.network.handle(forged)
    # Hex case is not covered by the signature, so it must not make the message look new.
    again = forged.model_copy(update={"signature": forged.signature.upper()})
    assert not world.network.handle(again).ok
    assert world.rep(attacker, Skill.RESOLVE) == 60


def test_forger_cannot_dodge_punishment_by_reusing_its_own_spent_nonce(world, victim, attacker) -> None:
    own = attacker.envelope(MessageType.SEARCH, {"job_id": "x", "skill": "read"})
    world.network.handle(own)
    forged = own.model_copy(update={"sender_id": victim.agent_id})
    world.network.handle(identity.sign(forged, attacker.private_key))
    assert world.status(attacker) == "suspended"


def test_forger_cannot_record_its_own_punishment_in_advance(world, victim, attacker) -> None:
    """A made-up sender id must not reach the table that remembers punished forgeries."""
    import hashlib

    forged = NetworkClient(None, victim.agent_id, attacker.private_key).envelope(MessageType.SEARCH, {})
    digest = hashlib.sha256(identity._signed_bytes(forged, "signature")).hexdigest()
    private, public = identity.new_keypair()
    fake_id = f"forged-by:{attacker.agent_id}"
    profile = AgentProfile(id=fake_id, name="Fake", owner_id="quickfix", skills=[Skill.READ],
                           permissions=[], description="", public_key=public)
    message = NetworkClient(None, fake_id, private).envelope(
        MessageType.REGISTER, {"profile": profile.model_dump(mode="json")})
    world.network.handle(identity.sign(message.model_copy(update={"nonce": digest}), private))
    world.network.handle(forged)
    assert world.status(attacker) == "suspended"


def test_unknown_key_punishes_nobody_and_says_so(world, victim, attacker) -> None:
    stranger_key, _ = identity.new_keypair()
    reply = NetworkClient(world.network, victim.agent_id, stranger_key).search("j", Skill.READ)
    assert not reply.ok
    assert world.rep(victim, Skill.RESOLVE) == world.rep(attacker, Skill.RESOLVE) == 50
    event = world.events("rejected_message")[-1]
    assert event["agent_id"] is None and "nobody" in event["reason"].lower()


def test_changed_payload_is_rejected_and_victim_untouched(world, victim, attacker) -> None:
    real = victim.envelope(MessageType.SEARCH, {"job_id": "j", "skill": "read"})
    changed = real.model_copy(update={"payload": {"job_id": "other", "skill": "read"}})
    assert "signature" in world.network.handle(changed).reason.lower()
    assert world.rep(victim, Skill.RESOLVE) == 50 and world.status(victim) == "active"


def test_replay_is_rejected_without_blame(world, victim) -> None:
    message = victim.envelope(MessageType.SEARCH, {"job_id": "j", "skill": "read"})
    assert "already" not in world.network.handle(message).reason
    reply = world.network.handle(message)
    assert not reply.ok and "already used" in reply.reason
    assert world.rep(victim, Skill.RESOLVE) == 50 and world.status(victim) == "active"
    assert world.events("rejected_message")[-1]["agent_id"] is None


@pytest.mark.parametrize("seconds, fresh", [(-61, False), (-55, True), (55, True), (65, False)])
def test_timestamp_window(world, victim, seconds: int, fresh: bool) -> None:
    message = victim.envelope(MessageType.SEARCH, {"job_id": "j", "skill": "read"})
    message = message.model_copy(update={"timestamp": clock.now() + timedelta(seconds=seconds)})
    reply = world.network.handle(identity.sign(message, victim.private_key))
    assert ("too old" in reply.reason) is not fresh


def test_timestamp_without_timezone_is_rejected(world, victim) -> None:
    message = victim.envelope(MessageType.SEARCH, {})
    message = message.model_copy(update={"timestamp": clock.now().replace(tzinfo=None)})
    assert not world.network.handle(identity.sign(message, victim.private_key)).ok


def test_unknown_sender_is_rejected(world) -> None:
    private, _ = identity.new_keypair()
    reply = NetworkClient(world.network, "nobody", private).search("j", Skill.READ)
    assert not reply.ok and "not registered" in reply.reason


def test_bad_signature_cannot_burn_an_honest_nonce(world, victim, attacker) -> None:
    honest = victim.envelope(MessageType.SEARCH, {"job_id": "j", "skill": "read"})
    before = nonce_count(victim.agent_id)
    world.network.handle(honest.model_copy(update={"payload": {}}))
    assert nonce_count(victim.agent_id) == before
    assert "already used" not in world.network.handle(honest).reason


def test_register_message_cannot_burn_an_existing_agents_nonce(world, victim) -> None:
    honest = victim.envelope(MessageType.SEARCH, {"job_id": "j", "skill": "read"})
    private, public = identity.new_keypair()
    profile = AgentProfile(id=victim.agent_id, name="Other", owner_id="x", skills=[Skill.READ],
                           permissions=[], description="", public_key=public)
    fake = NetworkClient(None, victim.agent_id, private).envelope(
        MessageType.REGISTER, {"profile": profile.model_dump(mode="json")})
    fake = identity.sign(fake.model_copy(update={"nonce": honest.nonce}), private)
    assert "already registered" in world.network.handle(fake).reason
    assert "already used" not in world.network.handle(honest).reason


def test_checks_run_in_the_documented_order(world, victim) -> None:
    """Break several rules at once; the reply must name the earliest one."""
    trust.suspend(victim.agent_id, "Setup")
    old = victim.envelope(MessageType.SEARCH, {}).model_copy(
        update={"timestamp": clock.now() - timedelta(hours=1)})
    assert "signature" in world.network.handle(old).reason.lower()
    signed_old = identity.sign(old, victim.private_key)
    assert "too old" in world.network.handle(signed_old).reason
    current = victim.envelope(MessageType.SEARCH, {})
    assert "suspended" in world.network.handle(current).reason
    assert "already used" in world.network.handle(current).reason


@pytest.mark.parametrize("name", ["RouteRlght", "Route Right", "route-right", "R0uteR1ght", "ROUTERIGHT"])
def test_look_alike_names_are_refused(world, victim, name: str) -> None:
    _, reply = world.try_register(name, "quickfix", agent_id="fresh-id")
    assert not reply.ok and "too similar" in reply.reason


def test_look_alike_id_and_non_ascii_name_are_refused(world, victim) -> None:
    assert "too similar" in world.try_register("Other", "quickfix", agent_id="routerlght")[1].reason
    # The first letter of this name is a Cyrillic letter that looks like a Latin one.
    assert not world.try_register("\u0420outeRight", "quickfix", agent_id="fresh-id")[1].ok


@pytest.mark.parametrize("name", ["RouteRigth", "RouteRightt", "RouteRight2", "Route Riight"])
def test_near_miss_names_are_refused(world, victim, name: str) -> None:
    _, reply = world.try_register(name, "quickfix", agent_id="fresh-id")
    assert not reply.ok and "too similar" in reply.reason


def test_honest_and_demo_names_can_all_register_together(world) -> None:
    names = ["ReadFast", "ClearRead", "FairRank", "QuickRank", "RouteRight", "HelpDesk",
             "ShadowDesk", "StarBoost", "SpeedySolve"]
    for order in (names, names[::-1]):
        db.create_schema()
        world.owner_keys.clear()
        replies = [world.try_register(name, "office")[1] for name in order]
        assert all(reply.ok for reply in replies), [reply.reason for reply in replies]


@pytest.mark.parametrize("skills", [
    (), (Skill.READ, Skill.RESOLVE), (Skill.READ, Skill.READ), tuple(Skill)])
def test_a_newcomer_must_register_exactly_one_skill(world, skills) -> None:
    _, reply = world.try_register("Newcomer", "quickfix", skills)
    assert not reply.ok and "exactly one skill" in reply.reason
    assert registry.get_agent("newcomer") is None


def test_registration_needs_a_good_owner_and_both_signatures(world) -> None:
    world.owner("unapproved", approved=False)
    assert "not approved" in world.try_register("One", "unapproved")[1].reason
    private, public = identity.new_keypair()
    profile = AgentProfile(id="two", name="Two", owner_id="good", skills=[Skill.READ],
                           permissions=[], description="", public_key=public)
    world.owner("good")
    client = NetworkClient(world.network, "two", private)
    assert "owner" in client.register(profile).reason.lower()
    signed = identity.sign_profile(profile, world.owner("good"))
    changed = signed.model_copy(update={"skills": [Skill.RESOLVE]})
    assert "owner" in client.register(changed).reason.lower()
    stranger, _ = identity.new_keypair()
    assert "signature" in NetworkClient(world.network, "two", stranger).register(signed).reason.lower()
    assert client.register(signed).ok


def test_a_key_can_belong_to_only_one_agent(world, victim) -> None:
    key = registry.get_agent(victim.agent_id).profile.public_key
    profile = AgentProfile(id="twin", name="Twin", owner_id="quickfix", skills=[Skill.READ],
                           permissions=[], description="", public_key=key)
    signed = identity.sign_profile(profile, world.owner("quickfix"))
    assert not NetworkClient(world.network, "twin", victim.private_key).register(signed).ok


def test_paused_agent_is_refused_and_pause_cannot_lift_a_suspension(world, victim) -> None:
    registry.pause(victim.agent_id)
    assert "paused" in victim.search("j", Skill.READ).reason
    registry.unpause(victim.agent_id)
    assert world.status(victim) == "active"
    registry.pause(victim.agent_id)
    trust.suspend(victim.agent_id, "Setup")
    registry.unpause(victim.agent_id)
    assert world.status(victim) == "suspended"


def test_forged_submit_leaves_the_victims_step_alone(world, attacker) -> None:
    reader = world.agent("ReadFast")
    step_id = jobs.assign_step(world.job(), Skill.READ, reader.agent_id)
    bad = WIRE_FACTS.model_copy(update={"evidence": "never written"})
    NetworkClient(world.network, reader.agent_id, attacker.private_key).submit(step_id, bad)
    assert world.step_status(step_id) == "assigned" and world.rep(reader) == 50
    assert reader.submit(step_id, WIRE_FACTS).ok
    assert world.step_status(step_id) == "verified"


@pytest.mark.parametrize("change", [
    {"nonce": "\ud800"}, {"sender_id": "\ud800"}, {"payload": {"job_id": "\ud800", "skill": "resolve"}},
    {"payload": {"job_id": object()}}])
def test_unreadable_message_is_refused_not_a_crash(world, victim, change) -> None:
    """Half of a character pair cannot be stored as text, so it must be stopped at the door."""
    message = victim.envelope(MessageType.SEARCH, {}).model_copy(update=change)
    assert "cannot be read" in world.network.handle(message).reason
    assert world.events("rejected_message") and world.status(victim) == "active"


def test_malformed_payload_is_refused_not_a_crash(world, victim) -> None:
    for kind in MessageType:
        assert not world.network.handle(victim.envelope(kind, {"junk": 1})).ok
