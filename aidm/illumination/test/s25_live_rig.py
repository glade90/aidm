"""The S25-shaped reviewed battle, lit, behind the real web app, with scripted models that answer as the live ones do.

Used by the 25 Dec UAT regressions (AIDM-DES-018.2.3): the session test and the Android-size browser test play the
same battle the owner played. The conversation script reports each light action twice, as the live model does.
"""
from __future__ import annotations

from aidm.bookkeeper.test.test_light_commands_live import command
from aidm.bookkeeper.test.test_light_completion_live import LiteralPlanner, also_reported, live_reply
from aidm.combat.dice import FixedRollSource
from aidm.combat.test.test_combat_session import FakeLogger
from aidm.combat.test.test_party_plan import NarrationPolicy
from aidm.combat.test.test_read_only_queries import Transport as DMTransport, reply as dm_reply
from aidm.config import load_config
from aidm.illumination.scenes import attach_lighting
from aidm.illumination.test.test_scenes import REFERENCE, s25_shaped, service_for
from aidm.web import create_chat_app

LANTERN = "alho-lantern"


def light(verb, words):
    return live_reply(words, command(verb, "alho", LANTERN, words), actor="alho")


def order(actor, words, **fields):
    return {**dm_reply("ACTION"), "intent_updates": [{**also_reported(actor, words), **fields}], "light_commands": []}


def app_for(replies, *, attacks=None):
    """(app, service, conversation transport, planner) for one lit S25 battle."""
    lit = attach_lighting((s25_shaped(),), REFERENCE).fixtures[0]
    conversation, planner = DMTransport(list(replies)), LiteralPlanner(attacks)
    dice = FixedRollSource((6, 3) + (1,) * 400)
    service = service_for(lit, conversation_agent=conversation.agent(), party_plan_agent=planner.agent(),
                          intent_policy=NarrationPolicy(), roll_source_factory=lambda: dice)
    app = create_chat_app(settings=load_config(environ={"AIDM_MODE": "test", "AIDM_REQUEST_TIMEOUT_SECONDS": "20"},
                                               dotenv_path="/definitely/nonexistent/.env"),
                          logger=FakeLogger(), combat_session_handler=service)
    return app, service, conversation, planner
