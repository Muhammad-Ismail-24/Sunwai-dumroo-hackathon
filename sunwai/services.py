"""The application operations used by the dashboard API."""

from collections.abc import Callable
from dataclasses import dataclass

from .contracts import AttackReport, Skill


@dataclass
class Services:
    """Operations supplied by the real application or a test fixture."""

    reset_demo: Callable[[], None]
    add_complaint: Callable[[str], str]
    process_all: Callable[[], None]
    stop: Callable[[str], None]
    resume: Callable[[], None]
    is_stopped: Callable[[], bool]
    pause_agent: Callable[[str], None]
    unpause_agent: Callable[[str], None]
    approve: Callable[[str], None]
    return_for_rework: Callable[[str, Skill, str], None]
    check_forgotten: Callable[[], list[str]]
    impersonation: Callable[[], AttackReport]
    fake_reviews: Callable[[], AttackReport]
    bad_work: Callable[[], AttackReport]


def real_services() -> Services:
    """Load the live operations when the application starts."""
    from . import alarm, control, pipeline, seed
    from .attacks import bad_work, fake_reviews, impersonation

    return Services(
        reset_demo=seed.reset_demo,
        add_complaint=seed.add_complaint,
        process_all=pipeline.process_all,
        stop=control.stop,
        resume=control.resume,
        is_stopped=control.is_stopped,
        pause_agent=control.pause_agent,
        unpause_agent=control.unpause_agent,
        approve=control.approve,
        return_for_rework=control.return_for_rework,
        check_forgotten=alarm.check_forgotten,
        impersonation=impersonation.run,
        fake_reviews=fake_reviews.run,
        bad_work=bad_work.run,
    )
