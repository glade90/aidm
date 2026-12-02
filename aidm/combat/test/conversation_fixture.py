"""Explicit test-only model fixture for legacy status/gateway regressions.

This is not a semantic evaluator or a production fallback. New DM tests
exercise the real structured transport boundary independently.
"""
from aidm.dm.combat_queries import ConversationDecision


class FixtureConversation:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def interpret(self, *, text, facts, history, trace_id):
        self.calls.append((text, facts, history, trace_id))
        answer = self.responses.get(text)
        if answer is None:
            return ConversationDecision("ACTION")
        return ConversationDecision("INFORMATION", answer, ("scope",))
