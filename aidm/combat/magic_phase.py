"""AIDM-DES-001.4.2 — the magic phase of a combat round: the part of CombatEngine that carries out spells.

Purpose: Take each caster's turn in the magic phase of its side: is the casting spoiled, can it still be done, and then the
         whole cast in one step (the spent spell, hit points, saving throws, lasting effects, journal).
Usage:   class CombatEngine(MagicPhase): ...        # only there; it works on the engine's own state, under its lock
Change Log: 2026-12-28 COSTA — first version.
            2027-01-02 COSTA — spells drawn at random for a test battle are told when it begins.

Order of one cast: roll everything (casting.resolve) → spend the spell → hit points → what was already in force reacts →
the new lasting effects begin → morale → outcome. A refusal or a missing die happens before the first change. When both
sides cast in a tied exchange, every cast is rolled against the same starting state and then all are committed together.
"""
from __future__ import annotations

from dataclasses import asdict

from aidm.geometry import SpatialError

from .calculation import saving_throw
from .dice import FixedRollOutOfRange, FixedRollsExhausted, InvalidRollSource
from .initiative import CAST, MAGIC_ACTIONS, RELEASE, AttackIntent
from .rules_reference import UnsupportedRule

_NO_DICE = (FixedRollsExhausted, FixedRollOutOfRange, InvalidRollSource)


class MagicPhase:
    casting = None                      # the encounter's CastingDesk; None: nobody can cast, and nothing here runs

    def _init_casting(self, casting) -> None:
        from .casting import CastingDesk, listed
        from .engine import Phase
        if not isinstance(casting, CastingDesk) or not self._managed_rounds:
            raise UnsupportedRule("Casting requires managed whole-round declarations")
        casting.attach(self)
        self.casting = casting
        for actor_id in casting.drew_lots():        # a test battle: the player has to be told what he has this time
            actor, names = self._actors[actor_id], casting.ready(actor_id)
            self._append(Phase.PRE_INITIATIVE, "SPELLS_PREPARED", actor.side_id, actor_id,
                         {"prepared": list(names), "player_visible": actor.side_id == self._party},
                         f"{actor.display_name} has prepared {listed(names)}" if actor.side_id == self._party else None)

    # ---- declaration -----------------------------------------------------------------------------------------------------
    def _magic_intent(self, actor, action: str) -> AttackIntent:
        if self.casting is None or not self.casting.is_caster(actor.encounter_actor_id):
            raise UnsupportedRule("This combatant cannot cast spells")
        return AttackIntent(actor.encounter_actor_id, actor.side_id, action)

    def cast_refusal(self, order):
        """Why this order to cast or release cannot be accepted now (a CastRefused), or None. Reads only."""
        from .casting import CastRefused
        with self._lock:
            if self.light_action_spent(order.actor_id):
                return CastRefused("ACTION_ALREADY_USED", f"{self._actors[order.actor_id].display_name} has already used "
                                   "this round's action on a light.")
            try:
                self.casting.check(order)
            except CastRefused as exc:
                return exc
            return None

    def _accept_spells(self, spells, declared, targets) -> dict:
        """Every declared cast or release with its verified details, or a refusal before anything is accepted."""
        orders = {o.actor_id: o for o in spells}
        wanted = {i: x.action for i, x in declared.items() if x.action in MAGIC_ACTIONS}
        if len(orders) != len(spells) or {i: o.action for i, o in orders.items()} != wanted:
            raise UnsupportedRule("Every spell order needs exactly its own details")
        for ident, order in orders.items():
            if targets[ident] != order.target_id:
                raise UnsupportedRule("The spell's target differs from the declaration")
            self.preflight_attack(ident, order.action, None, provenance=declared[ident].provenance)
            self.casting.accept(order)
        return orders

    # ---- one caster's turn ------------------------------------------------------------------------------------------------
    def _happened_to(self, actor_id: str) -> set[str]:
        """What has already happened to this combatant in the running round, in the event words a spell reading uses."""
        found: set[str] = set()
        for e in reversed(self._events):
            if e.round_index != self._round:
                break
            d = e.details
            if e.kind == "MOVEMENT_COMMITTED" and any(r["actor_id"] == actor_id and r["actual_feet"] > 0 for r in d["receipts"]):
                found.add("MOVES")
            if e.kind in ("MELEE_RESOLVED", "MISSILE_RESOLVED", "SPELL_RESOLVED") and d["target_id"] == actor_id:
                found.add("IS_ATTACKED")
                if d["hit"]:
                    found.add("IS_HIT")
                if d["damage"] > 0:
                    found.add("IS_DAMAGED")
        return found

    def _spoil_interrupted_casting(self, actor_id: str) -> bool:
        """An interrupted casting is lost, once and without an effect. True when that ended this caster's turn."""
        order = self._accepted_spells[actor_id]
        happened = self._happened_to(actor_id)
        passage = self.casting.interruption(order, happened)
        prepared = self.casting.prepared_for(order) if passage is not None else None
        if prepared is None:
            return False
        actor, before = self._actors[actor_id], self._version
        receipt = self.casting.spend(order, prepared, f"spoiled.r{self._round}.{actor_id}")
        self._version += 1
        name = self.casting.name_of(order)
        visible = self._player_visible(actor)
        self._append(self._active_phase, "SPELL_SPOILED", actor.side_id, actor_id,
                     {"spell": order.spell, "events": sorted(happened), "private_passage": passage,
                      "prepared_instance": prepared.instance_id, "resource_version": receipt.resource_version,
                      "dice_consumed": False, "player_visible": visible},
                     f"{actor.display_name} is interrupted while casting; {name} is lost" if visible else None, before=before)
        return True

    def _magic_ready(self, actor_id: str) -> bool:
        """Can the accepted order still be carried out? If not, the action is lost but the magic is kept."""
        from .casting import CastRefused
        from .spell_rules import SpellError
        order, actor = self._accepted_spells[actor_id], self._actors[actor_id]
        try:
            self.casting.check(order)
            return True
        except CastRefused as exc:
            code, text = exc.code, exc.fact
        except SpellError:
            code, text = "SPELL_TEXT_UNAVAILABLE", "The rules text could not be read just now."
        visible, name = self._player_visible(actor), self.casting.name_of(order)
        verb, kept = (("release", "It stays ready") if order.action == RELEASE else ("cast", "The spell is not lost"))
        self._append(self._active_phase, "SPELL_NOT_CAST", actor.side_id, actor_id,
                     {"spell": order.spell, "action": order.action, "reason": code, "dice_consumed": False, "spell_spent": False,
                      "player_visible": visible},
                     f"{actor.display_name} does not {verb} {name}. {text} {kept}" if visible else None)
        return False

    def _submit_magic(self, command, pending, actor) -> dict:
        """The same command, session and decision gate as every attack. The accepted order says what is cast."""
        from .engine import CombatError
        order = self._accepted_spells[command.actor_id]
        if command.modifier_decision is not None or command.target_id != order.target_id:
            raise CombatError("The command differs from the accepted spell")
        try:
            cast = self.casting.resolve(order, command.command_id)
        except _NO_DICE:
            self._blocked_reason = "Spell dice unavailable; inspect source before retry"
            self._append(self._active_phase, "SPELL_DICE_UNAVAILABLE", actor.side_id, command.actor_id,
                         {"player_visible": False, "command_id": command.command_id})
            raise CombatError(self._blocked_reason) from None
        except (UnsupportedRule, SpatialError) as exc:
            raise CombatError(str(exc)) from None
        before = self._version
        self._version += 1
        self._processed_ids.add(command.command_id)
        self._pending = None
        if cast.aim.prepared is not None:
            receipt = asdict(self.casting.spend(order, cast.aim.prepared, command.command_id))
        else:
            receipt = None
            used = max((s.missiles for s in cast.strikes), default=1)
            self.spend_effect_use(cast.aim.kept.instance_id, used, f"{command.command_id}:release")
        staged = {"kind": order.action, "actor_id": command.actor_id, "command": command, "cast": cast, "receipt": receipt}
        result = {"kind": order.action, "target_id": order.target_id, "version": self._version, "outcome": None}
        if self._simultaneous:
            self._simultaneous_effects.append(staged)
            self._append(self._active_phase, "SIMULTANEOUS_ACTION_STAGED", actor.side_id, command.actor_id,
                         {"command_id": command.command_id, "kind": order.action, "pending_round_resolution": True}, before=before)
            return {**result, "pending_simultaneous_resolution": True}
        self._commit_magic((staged,), before)
        if not self._blocked_reason:
            self._check_outcome()
        return {**result, "version": self._version, "outcome": self._outcome,
                "damage": sum(s.damage for s in cast.strikes)}

    def _resolve_simultaneous_magic(self) -> None:
        """Both sides cast at the same moment: one commit of everything that was rolled against the starting state."""
        staged, before = tuple(self._simultaneous_effects), self._version
        self._version += 1
        self._simultaneous, self._simultaneous_effects = False, []
        self._commit_magic(staged, before)
        self._append(self._active_phase, "SIMULTANEOUS_EXCHANGE_COMMITTED", None, None,
                     {"simultaneous": True, "action_count": len(staged), "all_eligible_actions_resolved": True},
                     f"Round {self._round} simultaneous magic resolves" if len(staged) > 1 else None, before=before)

    # ---- the commit ----------------------------------------------------------------------------------------------------------
    def _commit_magic(self, staged, before: int) -> None:
        start = dict(self._hp)
        for s in (s for row in staged for s in row["cast"].strikes):
            self._hp[s.target_id] = max(0, self._hp[s.target_id] - s.damage)
        if self._hp != start:
            self._refresh_dead_occupancy()
        fallen = {t for t in start if start[t] > 0 and self._hp[t] == 0}
        rows = []
        for row in staged:
            rows.append((row["cast"], self._journal_cast(row, start, fallen, before, len(staged) > 1)))
        for cast, event in rows:        # what was in force before reacts first: a new state never answers its own casting
            for n, facts in enumerate(self._cast_events(cast, start)):
                self._effects_react(facts, f"{self.definition.encounter_id}:event:{event.seq}:{n}")
        for cast, event in rows:
            left = tuple(p for p in cast.proposals if p.subject_id not in self._actors or not self._is_dead(p.subject_id))
            if left and not self._blocked_reason:
                self.casting.remember(cast)
                try:
                    self.apply_effect(left, f"{self.definition.encounter_id}:event:{event.seq}:leaves")
                except (UnsupportedRule, SpatialError):
                    self._effect_failure()
        if not self._blocked_reason and any(cast.strikes for cast, _ in rows):
            self._observe_morale(f"combat{len(self._events)}")

    @staticmethod
    def _cast_events(cast, start):
        """The verified events of one cast, in the words active effects use. A harmful spell attacks whomever it reaches.

        A creature it cannot affect was attacked all the same: "in any way, hit or miss".
        """
        caster = cast.order.actor_id
        if cast.order.action == CAST:
            yield [("CASTS", caster, None, None)]
        for s in cast.strikes if cast.aim.way.harmful else ():
            rows = [("ATTACKS", caster, s.target_id, None), ("IS_ATTACKED", s.target_id, caster, None)]
            if s.damage > 0:
                rows += [("IS_HIT", s.target_id, caster, None), ("IS_DAMAGED", s.target_id, caster, None)]
                if 0 < start[s.target_id] <= s.damage:
                    rows.append(("FALLS", s.target_id, caster, None))
            yield rows

    def _journal_cast(self, row, start, fallen, before, simultaneous):
        """One private record of the whole cast and one for each creature it reached; public lines name only what is seen."""
        cast, command = row["cast"], row["command"]
        order, aim, actor = cast.order, cast.aim, self._actors[cast.order.actor_id]
        name, seen = aim.definition.name, self._player_visible(actor)
        target = self._actors.get(aim.target_id)
        verb = "releases" if order.action == RELEASE else "casts"
        where = {"SELF": " and keeps it ready" if any(r.kind == "HOLD" for r in aim.way.results) else "",
                 "CREATURE": f" at {target.display_name}" if target else "",
                 "OBJECT": f" on something {target.display_name} carries" if target and target is not actor else
                           " on something carried" if target else " on an object",
                 "PLACE": f" at a spot {round(aim.distance_ft or 0):g} ft away"}[aim.way.aim]
        self._append(self._active_phase, "SPELL_RELEASED" if order.action == RELEASE else "SPELL_CAST", actor.side_id,
                     order.actor_id,
                     {"command_id": command.command_id, "spell": order.spell, "spell_version": aim.definition.key.record_date,
                      "way": aim.way.way, "aim": aim.way.aim, "prepared_instance": aim.prepared and aim.prepared.instance_id,
                      "spend_receipt": row["receipt"], "kept_effect_id": aim.kept and aim.kept.instance_id,
                      "reading_key": aim.reading.key, "target_id": aim.target_id, "point_ft": aim.point,
                      "distance_ft": aim.distance_ft, "range_ft": aim.definition.range_feet,
                      "area_radius_ft": aim.way.area_radius_ft, "in_area": list(aim.members),
                      "hit_dice_rolls": [self._raw(r) for r in cast.pool_rolls],
                      "hit_dice_total": sum(r.face for r in cast.pool_rolls) if cast.pool_rolls else None,
                      "affected": [s.target_id for s in cast.strikes if s.affected],
                      "not_affected": [list(x) for x in cast.left_out]
                                      + [[s.target_id, "CANNOT_BE_AFFECTED"] for s in cast.strikes if not s.affected],
                      "lasting": [{"state": r.state.state, "text": [r.state.text_id, r.state.version], "seconds": seconds,
                                   "lasts": self.casting.in_units(r, order.actor_id, dice),
                                   "rolls": [self._raw(x) for x in dice]} for r, seconds, dice in cast.lasting],
                      "spent": name if aim.prepared is not None else None,
                      "still_prepared": list(self.casting.ready(order.actor_id)),
                      "graph_snapshot_version": self.spatial_provider.snapshot().graph_snapshot_version,
                      "game_seconds": self.effects.now, "rules_profile_ref": self.profile.profile_id,
                      "simultaneous": simultaneous, "private_original_player_text": command.original_player_text,
                      "private_correlation_id": command.correlation_id or command.command_id, "player_visible": seen},
                     f"{actor.display_name} {verb} {name}{where}" if seen and (target is None or self._player_visible(target))
                     else f"{actor.display_name} {verb} {name}" if seen else None, before=before)
        event, shown = self._events[-1], False
        for s in cast.strikes:
            victim, fell = self._actors[s.target_id], s.target_id in fallen and s.damage > 0
            fallen.discard(s.target_id)                                 # a fall is told once
            visible = self._player_visible(victim)
            text = self._strike_text(name, victim.display_name, s, aim.way) if visible and seen else None
            shown = shown or visible
            self._append(self._active_phase, "SPELL_RESOLVED", victim.side_id, order.actor_id,
                         {"command_id": command.command_id, "spell": order.spell, "target_id": s.target_id,
                          "spell_name": name, "damage_throws": [list(x) for x in s.damage_throws],
                          "saving_throw": saving_throw(s.save), "protection_saves": [
                              saving_throw(x, granted_by=self.casting.called(x.request.source_rule_ref))
                              for x in s.protection_saves],
                          "missiles": s.missiles, "missiles_stopped": s.stopped,
                          "hit": s.affected and (s.damage > 0 or (s.save is None or not s.save.success) and s.stopped == 0),
                          "damage": s.damage, "damage_rolls": [self._raw(r) for r in s.damage_rolls],
                          "hp_before": start[s.target_id], "hp_after": self._hp[s.target_id], "fell": fell,
                          "states": [r.state.state for r in s.results if r.state], "simultaneous": simultaneous,
                          **({} if s.affected else {"private_why": self.casting.why_unaffected(aim, s.target_id)}),
                          "player_visible": visible}, text, before=before)
            notice = self._unseen_damage_notice(actor, victim, True, s.damage)
            if notice is not None:
                self._append_unseen_damage(self._events[-1], victim, notice, s.damage, delivery="MAGIC",
                                           simultaneous=simultaneous, fell=fell, before=before)
        if aim.way.area_radius_ft and seen and not shown:
            # The same line whether nobody or only an unseen creature was reached: the log never tells which.
            self._append(self._active_phase, "SPELL_NO_VISIBLE_EFFECT", actor.side_id, order.actor_id,
                         {"spell": order.spell, "player_visible": True}, f"{name} has no effect that anyone can see", before=before)
        return event

    @staticmethod
    def _strike_text(name, victim, s, way) -> str | None:
        behind = "; it appears behind" if any(r.on == "BEHIND_TARGET" for r in s.results) else ""
        if not s.affected:              # what everybody sees; the reason stays with the referee
            return f"{name} has no effect on {victim}{behind}"
        if s.missiles:
            return (f"{name} hits {victim} for {s.damage} damage" if s.damage else
                    f"{victim}'s protection stops {name}" if s.stopped else f"{name} does {victim} no harm")
        if s.save is not None and s.save.success:
            return f"{victim} withstands {name}{behind}"
        return None                     # what began is told by the effect's own line

    # ---- later ----------------------------------------------------------------------------------------------------------------
    def _settle_later_saves(self) -> None:
        """Whoever is due another saving throw against a lasting spell makes it now, each deadline once."""
        if self.casting is None or self._outcome:
            return
        for _ in range(64):
            due = [x for x in self.effects.checks_due() if self.casting.saves_later(x[1])]
            if not due or self._blocked_reason:
                return
            for _, effect_id, at in due:
                self.make_later_save(effect_id, f"{effect_id}:due:{at}", due_at=at)

    def make_later_save(self, effect_id: str, event_id: str, *, due_at: int | None = None):
        """One repeated saving throw against a lasting spell. Trusted host code only.

        With `due_at` it settles that recorded deadline. Without it, the caller states that the interval has passed: a
        month has no length in seconds until the calendar exists, so nothing here pretends to know when that is.
        """
        with self._lock:
            effect = self.effects.conditions.find(effect_id)
            receipt, following = self.casting.later_save(effect_id, event_id)
            self._append(self._active_phase, "SPELL_SAVE_REPEATED", None, effect.actor_id,
                         {"effect_id": effect_id, "due_at": due_at, "saving_throw": saving_throw(receipt), "player_visible": False,
                          "about": f"{self.effects.name_of(effect_id)} {'ends' if receipt.success else 'goes on'}"})
            if due_at is not None:
                self.record_effect_check(effect_id, due_at, receipt.success, event_id,
                                         next_check_seconds=None if receipt.success else following)
            elif receipt.success:
                self.end_effect(effect_id, "CHECK_SUCCEEDS", event_id)
            return receipt

    def _close_casting(self) -> None:
        """The fight is over: the spent spells go back to the Expedition's account once; nothing is recovered or forgotten."""
        if self.casting is None:
            return
        try:
            self._append(self._active_phase, "SPELLS_SETTLED", None, None,
                         {"casters": self.casting.close(), "player_visible": False})
        except ValueError:
            self._blocked_reason = "Spell account could not be settled"
            self._append(self._active_phase, "SPELL_SETTLEMENT_FAILED", None, None, {"player_visible": False})
