"""Legacy scripted v2 fixtures only; never imported by production.
Preserve deterministic integration and parser tests without asserting a
fabricated semantic review. New v3 tests exercise the production subclass.
"""
from aidm.combat.modifiers import LegacyModelModifierAgent, _parse_model_decision


class LegacyFixtureModifierAgent(LegacyModelModifierAgent):
    def _parse_response(self, raw, context):
        return _parse_model_decision(raw, context)
