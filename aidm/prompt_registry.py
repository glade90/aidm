"""DES-042.3 trusted immutable package-relative prompt registry.

Only fixed resource slots in reviewed task text; no dynamic expressions,
user-controlled paths, dispatch or model tools. Decompose the existing
instructions without changing a byte of the rendered provider request.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from importlib.resources import files
import json
from pathlib import Path, PurePosixPath
import re
from types import MappingProxyType

MAX_BYTES = 128 * 1024
TASK_IDS = frozenset(("DM-01","CB-01","CB-02","CB-03","CB-04","CB-05","CB-06",
                      "CB-07","CB-08","CB-09","CB-10","LG-01","LG-02"))
# A new prompt starts here: hashed and testable, but NOT approved for live use. instructions() refuses it until the owner
# approves it, when the id moves to TASK_IDS and the manifest rows change from "proposed" to "approved". A new fragment of
# an approved prompt can be "proposed" in the same way: fragment() refuses it, and the prompt itself is unchanged.
PROPOSED_TASK_IDS = frozenset(("CB-11",))
_ALL_TASK_IDS = TASK_IDS | PROPOSED_TASK_IDS
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")
_REV = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+\Z")
_HASH = re.compile(r"[0-9a-f]{64}\Z")
_RESOURCE_FIELDS = frozenset(("id","type","revision","path","sha256","owner","status",
                              "purpose","allowed_tasks","role","dependencies","approval"))
_BIND_FIELDS = frozenset(("task_id","revision","prompt","persona","skills","repair_skills",
                          "model_tools","context_contract","response_contract","host_operations",
                          "composition","compatibility_fragments","components"))
_SLOT = re.compile(r"\[\[AIDM:(PERSONA|SK-0[1-5](?:-[2-9])?)\]\]")
_VARIANT = re.compile(r"<!-- AIDM:VARIANT ([A-Z0-9-]+) -->\n(.*?)\n<!-- AIDM:END -->\n", re.DOTALL)


class ResourceInstruction(str):
    """Marker for host-loaded text; byte-identical to the old plain string."""


class PromptResourceError(ValueError):
    """Stable diagnostic only: never echo path, bytes, prompts or provider data."""


def _require(condition, code):
    if not condition:
        raise PromptResourceError(code)


def _matches(regex, value):
    return isinstance(value, str) and regex.fullmatch(value) is not None


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, "DUPLICATE_JSON_KEY")
        result[key] = value
    return result


def _json(raw):
    try:
        return json.loads(raw, object_pairs_hook=_pairs)
    except (ValueError, UnicodeError):
        raise PromptResourceError("INVALID_RESOURCE_JSON") from None


def _read(root, path):
    _require(isinstance(path, str) and re.fullmatch(r"[A-Za-z0-9_./-]+", path)
             and not path.startswith("/") and not any(p in ("", ".", "..") for p in path.split("/")),
             "UNSAFE_RESOURCE_PATH")
    segments = PurePosixPath(path).parts
    child = root.joinpath(*segments)
    if isinstance(root, Path):
        _require(child.resolve().is_relative_to(root.resolve()), "RESOURCE_PATH_ESCAPE")
        # Protected source packages do not depend on symlink targets.
        _require(not any(root.joinpath(*segments[:i]).is_symlink()
                         for i in range(1, len(segments)+1)), "RESOURCE_SYMLINK")
    try:
        with child.open("rb") as handle:
            raw = handle.read(MAX_BYTES+1)
        _require(0 < len(raw) <= MAX_BYTES, "RESOURCE_SIZE")
        raw.decode("utf-8", errors="strict")
        return raw
    except (OSError, UnicodeError):
        raise PromptResourceError("RESOURCE_UNAVAILABLE") from None


def _ids(value, *, unique=True):
    return (isinstance(value, list) and all(isinstance(x, str) and x for x in value)
            and (not unique or len(value) == len(set(value))))


@dataclass(frozen=True)
class Resource:
    id: str
    revision: str
    sha256: str
    kind: str
    text: str
    tasks: tuple[str, ...]
    role: str
    dependencies: tuple[str, ...]
    approved: bool = True

    @property
    def ref(self):
        return self.id + "@" + self.revision

    def identity(self):
        from aidm.telemetry import ResourceIdentity
        return ResourceIdentity(self.id, self.revision, self.sha256)


@dataclass(frozen=True)
class Component:
    slot: str
    family: Resource
    variant: str
    text: str

    def identity(self):
        from aidm.telemetry import ResourceIdentity
        return ResourceIdentity(self.family.id+":"+self.variant, self.family.revision,
                                sha256(self.text.encode("utf-8")).hexdigest())


def _variants(resource):
    """Read exact Markdown variant bodies. Markers are not sent to a model."""
    variants = {}
    cursor = 0
    for m in _VARIANT.finditer(resource.text):
        name, body = m.groups()
        _require(m.start()==cursor and name not in variants and bool(body)
                 and "<!-- AIDM:" not in body and "[[AIDM:" not in body,
                 "INVALID_COMPONENT_VARIANTS")
        variants[name] = body
        cursor = m.end()
    _require(cursor==len(resource.text) and bool(variants), "INVALID_COMPONENT_VARIANTS")
    return variants


@dataclass(frozen=True)
class Binding:
    task_id: str
    revision: str
    resource: Resource
    prompt: Resource
    persona: Resource
    skills: tuple[Resource, ...]
    repair_skills: tuple[Resource, ...]
    context_contract: str
    response_contract: str
    host_operations: tuple[str, ...]
    fragments: MappingProxyType
    components: tuple[Component, ...]
    rendered: str


@dataclass(frozen=True)
class PromptRegistry:
    resource_set: object
    resources: MappingProxyType
    tasks: MappingProxyType
    proposed: MappingProxyType = MappingProxyType({})

    def require_task(self, task_id):
        _require(not (isinstance(task_id, str) and task_id in self.proposed), "PROMPT_NOT_APPROVED")
        _require(isinstance(task_id, str) and task_id in self.tasks, "UNKNOWN_TASK")
        return self.tasks[task_id]

    def instructions(self, task_id):
        return self.require_task(task_id).rendered

    def fragment(self, task_id, name):
        binding = self.require_task(task_id)
        _require(isinstance(name, str) and name in binding.fragments, "UNKNOWN_FRAGMENT")
        _require(binding.fragments[name].approved, "PROMPT_NOT_APPROVED")
        return binding.fragments[name].text

    def telemetry(self, task_id, instructions, contract):
        binding = self.proposed.get(task_id) or self.require_task(task_id)
        _require(contract == binding.response_contract, "RESPONSE_CONTRACT_MISMATCH")
        _require(isinstance(instructions, str) and instructions == binding.rendered,
                 "INSTRUCTION_MISMATCH")
        active_persona = next((c.family.identity() for c in binding.components
                               if c.slot=="PERSONA"), None)
        active_skills = tuple(dict.fromkeys(c.family.identity() for c in binding.components
                                             if c.slot!="PERSONA"))
        # The legacy repair prose is a separate dynamic fragment, never
        # inserted into initial instructions. Record its skill only on CB-08.
        if "repair_contract" in binding.fragments:
            active_skills += tuple(r.identity() for r in binding.repair_skills
                                   if r.identity() not in active_skills)
        return dict(resource_set=self.resource_set, instruction_origin="RESOURCE",
                    persona=active_persona, skills=active_skills,
                    task_binding=binding.resource.identity(), task_prompt=binding.prompt.identity(),
                    fragments=(*tuple(c.identity() for c in binding.components),
                               *tuple(r.identity() for r in binding.fragments.values())))


def load_registry(root):
    """Trusted test injection or packaged resources only; never request paths."""
    from aidm.telemetry import ResourceIdentity
    raw = _read(root, "manifest.json")
    manifest = _json(raw)
    _require(isinstance(manifest, dict) and set(manifest) ==
             {"schema_revision","resource_set_id","revision","source_sha","resources"},
             "MANIFEST_SHAPE")
    _require(type(manifest["schema_revision"]) is int and manifest["schema_revision"] == 1
             and _matches(_ID, manifest["resource_set_id"]) and _matches(_REV, manifest["revision"])
             and isinstance(manifest["source_sha"], str)
             and re.fullmatch(r"[0-9a-f]{40}", manifest["source_sha"]) is not None,
             "MANIFEST_VERSION")
    rows = manifest["resources"]
    _require(isinstance(rows, list) and 0 < len(rows) <= 128, "MANIFEST_RESOURCES")
    resources = {}
    seen_ids, seen_paths = set(), set()
    for row in rows:
        _require(isinstance(row, dict) and set(row) == _RESOURCE_FIELDS, "RESOURCE_SHAPE")
        _require(_matches(_ID,row["id"]) and _matches(_REV,row["revision"])
                 and _matches(_HASH,row["sha256"]) and row["type"] in
                 ("task","binding","persona","skill","fragment")
                 and all(isinstance(row[k], str) and row[k] for k in ("owner","purpose","role","approval"))
                 and _ids(row["allowed_tasks"]) and set(row["allowed_tasks"]) <= _ALL_TASK_IDS
                 and (row["status"] == "proposed" if row["allowed_tasks"] and set(row["allowed_tasks"]) <= PROPOSED_TASK_IDS
                      else row["status"] == "approved" or (row["status"], row["type"]) == ("proposed", "fragment"))
                 and _ids(row["dependencies"]), "RESOURCE_METADATA")
        _require(isinstance(row["path"], str) and row["id"] not in seen_ids
                 and row["path"].casefold() not in seen_paths, "DUPLICATE_RESOURCE")
        seen_ids.add(row["id"])
        seen_paths.add(row["path"].casefold())
        body = _read(root, row["path"])
        _require(sha256(body).hexdigest() == row["sha256"], "RESOURCE_HASH_MISMATCH")
        r = Resource(row["id"],row["revision"],row["sha256"],row["type"],body.decode("utf-8"),
                     tuple(row["allowed_tasks"]),row["role"],tuple(row["dependencies"]),row["status"]=="approved")
        resources[r.ref] = r

    def resolve(ref, kind=None, task=None):
        _require(isinstance(ref, str) and ref in resources, "UNRESOLVED_RESOURCE")
        r = resources[ref]
        _require(kind is None or r.kind == kind, "RESOURCE_TYPE_MISMATCH")
        _require(task is None or task in r.tasks, "RESOURCE_TASK_MISMATCH")
        return r

    done, visiting = set(), set()
    def visit(ref):
        _require(ref not in visiting, "RESOURCE_DEPENDENCY_CYCLE")
        if ref in done:
            return
        visiting.add(ref)
        for dep in resolve(ref).dependencies:
            visit(dep)
        visiting.remove(ref)
        done.add(ref)
    for ref in resources:
        visit(ref)

    # The existing provider audit map is code-owned and already binds each
    # operation to its task and response contract. Validate that boundary
    # here as well, before constructing even an offline model adapter.
    from aidm.provider_audit import _TASKS
    contracts = {task: contract for task, _, _, _, contract in _TASKS.values()}
    _require(set(contracts) == _ALL_TASK_IDS, "HOST_TASK_SET_MISMATCH")
    host_ops = frozenset((
        "FACTS_FOR","VALIDATE_DECISION","ROUTE_ACTION","PLAN_CONTEXT",
        "VALIDATE_ORDER","ENGINE_EXECUTE","SOURCE_GUIDANCE","PROPOSE_SCOPED",
        "VALIDATE_INTENT","VERIFY_CANDIDATE","VALIDATE_CONDITION",
        "CONDITION_RUNTIME","VERIFIED_PUBLIC_EVENTS","PARSE_NARRATION",
        "MELEE_CONTEXT_BUILD","MELEE_PROPOSAL_VALIDATE","MELEE_RESOLVE",
        "MODIFIER_CONTEXT_BUILD","MODIFIER_VALIDATE","SAVE_CONTEXT",
        "PARSE_SAVE","SAVING_THROW_TOOL","EFFECT_CONTEXT","EFFECT_RULES_VALIDATE",
        "SPELL_CONTEXT","SPELL_READING_VALIDATE"))
    family_variants = {r.ref:_variants(r) for r in resources.values()
                       if r.kind in ("persona","skill")}
    tasks = {}
    for r in resources.values():
        if r.kind != "binding":
            continue
        b = _json(r.text)
        _require(isinstance(b, dict) and set(b) == _BIND_FIELDS, "BINDING_SHAPE")
        task = b["task_id"]
        _require(isinstance(task, str) and task in _ALL_TASK_IDS and task not in tasks
                 and r.id == "BIND-"+task and b["revision"] == r.revision
                 and r.tasks == (task,) and b["composition"] == "DECOMPOSED_EXACT"
                 and b["model_tools"] == []
                 and b["context_contract"] == task+"-CONTEXT@1"
                 and b["response_contract"] == contracts[task] and _ids(b["host_operations"])
                 and set(b["host_operations"]) <= host_ops
                 and _ids(b["skills"]) and _ids(b["repair_skills"])
                 and isinstance(b["compatibility_fragments"],dict)
                 and isinstance(b["components"],dict),
                 "BINDING_CONTRACT")
        prompt = resolve(b["prompt"],"task",task)
        persona = resolve(b["persona"],"persona",task)
        _require(prompt.role == persona.id == r.role and prompt.id == "TASK-"+task,
                 "BINDING_ROLE_MISMATCH")
        skills = tuple(resolve(ref,"skill",task) for ref in b["skills"])
        repair = tuple(resolve(ref,"skill",task) for ref in b["repair_skills"])
        fragments = {k:resolve(ref,"fragment",task) for k,ref in b["compatibility_fragments"].items()}
        _require(all(_matches(_ID,k) and fr.role == persona.id for k,fr in fragments.items()),
                 "BINDING_FRAGMENT")
        expected = (prompt.ref, persona.ref, *(s.ref for s in skills), *(s.ref for s in repair),
                    *(fr.ref for fr in fragments.values()))
        _require(r.dependencies == expected, "BINDING_DEPENDENCY_MISMATCH")
        # Explicit named slots are the only supported composition. No
        # interpolation from requests/context, recursive evaluation or
        # implicit separator normalization. Placement preserves legacy bytes.
        slots = _SLOT.findall(prompt.text)
        _require(len(slots)==len(set(slots)) and set(slots)==set(b["components"])
                 and bool(slots), "COMPONENT_SLOT_MISMATCH")
        families = {s.id:s for s in (*skills,*repair)}
        components = []
        for slot in slots:
            family = persona if slot=="PERSONA" else families.get(slot[:5])
            _require(family is not None, "COMPONENT_NOT_AUTHORIZED")
            variant = b["components"][slot]
            _require(isinstance(variant,str) and variant in family_variants[family.ref],
                     "UNKNOWN_COMPONENT_VARIANT")
            components.append(Component(slot,family,variant,family_variants[family.ref][variant]))
        by_slot = {c.slot:c.text for c in components}
        rendered = _SLOT.sub(lambda m:by_slot[m[1]], prompt.text)
        _require("[[AIDM:" not in rendered and 0<len(rendered.encode("utf-8"))<=MAX_BYTES,
                 "INVALID_RENDERED_INSTRUCTIONS")
        tasks[task] = Binding(task,r.revision,r,prompt,persona,skills,repair,b["context_contract"],
                              b["response_contract"],tuple(b["host_operations"]),MappingProxyType(fragments),
                              tuple(components),rendered)
    _require(TASK_IDS <= set(tasks), "INCOMPLETE_TASK_SET")
    return PromptRegistry(ResourceIdentity(manifest["resource_set_id"],manifest["revision"],
                         sha256(raw).hexdigest()),MappingProxyType(resources),
                         MappingProxyType({k:v for k,v in tasks.items() if k in TASK_IDS}),
                         MappingProxyType({k:v for k,v in tasks.items() if k in PROPOSED_TASK_IDS}))


@lru_cache(maxsize=1)
def registry():
    return load_registry(files("aidm").joinpath("resources"))


def instructions_for(task_id):
    return ResourceInstruction(registry().instructions(task_id))


def proposed_instructions(task_id):
    """The exact text of an unapproved prompt, for evaluation and owner review only.

    A play session may use it only on a host that opted in to that acceptance test and is not a production host
    (AIDM_SPELL_LAB for CB-11). Everywhere else instructions_for() refuses it.
    """
    binding = registry().proposed.get(task_id)
    _require(binding is not None, "UNKNOWN_TASK")
    return ResourceInstruction(binding.rendered)


def is_approved(task_id):
    return task_id in registry().tasks


def fragment_for(task_id, name):
    return registry().fragment(task_id, name)


def proposed_fragment(task_id, name):
    """A text that is supplied with a prompt, approved or not, under the same limits as proposed_instructions()."""
    binding = registry().proposed.get(task_id) or registry().require_task(task_id)
    _require(name in binding.fragments, "UNKNOWN_FRAGMENT")
    return binding.fragments[name].text
