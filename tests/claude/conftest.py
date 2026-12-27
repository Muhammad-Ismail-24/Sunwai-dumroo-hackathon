"""Give each trust test its own empty network."""

import pytest

from trust_world import World


@pytest.fixture
def world(fresh_db) -> World:
    """A network with no owners, agents or jobs yet."""
    return World()
