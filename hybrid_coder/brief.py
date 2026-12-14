"""Pinned feature input, operator policy and independent check provenance."""

from dataclasses import dataclass
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import re
import shlex

from .controller import artifact
from .plan import (
    PLAN_FILE,
    STATE,
    LOG,
    cli_fixture,
    distinct,
    fields,
    identifier,
    load_plan,
    parse_json,
    path_name,
)
from .plan_git import git, target_origin
from .project001 import sha

BRIEF = ".hybrid/brief.md"
DEFAULTS = dict(
    pattern="*.py",
    create=True,
    protect=[],
    review="targeted",
    examples=False,
    checks=[],
    regressions=[],
    calls=32,
    seconds=1800,
    context="",
)
PROTECTED = re.compile(
    r"(^|_)(tests?|verification|verifier|verify|checks?|credentials?|secrets?|env|keys?|tokens?|passwords?|config|settings|deploy|setup|conftest|sitecustomize|usercustomize|__init__)(_|\.|$)",
    re.I,
)


def encode(data):
    return json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False).encode()


def identity(origin, ref):
    return sha(json.dumps([origin, ref]).encode())


def profile_path(key):
    home = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return home / "hybrid-coder/profiles" / (key + ".json")


def create_profile(checkout, branch, **options):
    directory, ref, origin = target_origin(checkout, branch)
    key = identity(origin, ref)
    path = profile_path(key)
    if path.resolve().is_relative_to(directory):
        raise ValueError("Keep workstation profiles outside the target.")
    policy = dict(DEFAULTS, **options, identity=key)
    validate_policy(policy, key)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.exists() or path.is_symlink():
        raise ValueError(f"Review the existing profile at {path}.")
    artifact(path, encode(policy))
    return path


def validate_policy(policy, key):
    fields(policy, "identity " + " ".join(DEFAULTS))
    pattern = policy["pattern"]
    if (
        policy["identity"] != key
        or policy["review"] not in ("mechanical", "targeted")
        or not isinstance(pattern, str)
        or not re.fullmatch(r"(?:[A-Za-z_]\w*/)*[A-Za-z_0-9]*\*?\.py", pattern, re.ASCII)
        or any(type(policy[k]) is not bool for k in ("create", "examples"))
        or any(
            type(policy[k]) is not int or not 1 <= policy[k] <= DEFAULTS[k]
            for k in ("calls", "seconds")
        )
        or not isinstance(policy["context"], str)
        or len(policy["context"].encode()) > 8192
        or not all(isinstance(policy[k], list) for k in ("checks", "regressions"))
    ):
        raise ValueError(
            "Invalid or stale workstation profile. Check identity, Python pattern and limits."
        )
    distinct(policy["protect"], path_name, nonempty=False)


def allowed(policy, name):
    path = Path(path_name(name))
    pattern = Path(policy["pattern"])
    return (
        path.parent == pattern.parent
        and fnmatchcase(path.name, pattern.name)
        and re.fullmatch(r"[a-zA-Z_]\w*\.py", path.name, re.ASCII)
        and not any(
            PROTECTED.search(p) or p.lower() in ("docs", "scripts", "ci", "deployment")
            for p in path.parts
        )
        and name.casefold() not in {p.casefold() for p in policy["protect"]}
    )


def parse_brief(raw):
    if len(raw) > 12288:
        raise ValueError(f"{BRIEF} exceeds 12 KiB.")
    body = raw.decode("utf-8").replace("\r\n", "\n")
    headings = ["Goal", "Constraints", "Acceptance", "Out of scope", "Examples"]
    parts = {}
    acceptance = {}
    examples = []
    milestone = baseline = section = None
    number = 0
    try:
        for number, line in enumerate(body.split("\n"), 1):
            if any(ord(c) < 32 and c != "\t" for c in line):
                raise ValueError("Use LF or CRLF text.")
            if not line.strip():
                continue
            if milestone is None:
                if not line.startswith("# "):
                    raise ValueError("Expected # <milestone-id>.")
                milestone = identifier(line[2:])
            elif baseline is None:
                if not line.startswith("Baseline: "):
                    raise ValueError("Expected Baseline: none or the previous plan ID.")
                baseline = identifier(line[10:])
                if baseline == milestone:
                    raise ValueError("Use a fresh milestone distinct from the baseline.")
            elif line.lstrip().startswith("#"):
                if section and not parts[section]:
                    raise ValueError(f"Empty {section} section.")
                section = line[3:]
                if len(parts) == 5 or line != "## " + headings[len(parts)]:
                    raise ValueError("Unknown, duplicate or out-of-order heading.")
                parts[section] = []
            else:
                if not section or line.lstrip().startswith("Baseline:"):
                    raise ValueError("Unexpected text or repeated baseline.")
                parts[section].append(line)
                if section == "Acceptance":
                    key = f"A{len(acceptance) + 1}"
                    prefix = f"- {key} "
                    if not line.startswith(prefix) or not line[len(prefix) :].strip():
                        raise ValueError(f"Expected {prefix}<requirement>.")
                    acceptance[key] = line[len(prefix) :]
                if section == "Examples":
                    case = parse_json(line, "example")
                    if (
                        not isinstance(case, list)
                        or len(case) != 6
                        or case[0] not in list(acceptance)
                    ):
                        raise ValueError("Expected six example fields and a known criterion.")
                    key, entry, args, code, out, err = case
                    spec = cli_fixture(
                        dict(
                            entrypoint=entry,
                            cases=[
                                dict(
                                    id=f"case-{len(examples) + 1}",
                                    args=args,
                                    exit=code,
                                    stdout=out,
                                    stderr=err,
                                    stdin="",
                                )
                            ],
                        )
                    )
                    examples.append(dict(spec, covers=[key]))
        if len(parts) < 4 or not parts[section]:
            raise ValueError("Missing required section or empty section.")
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"{BRIEF} line {number}: {exc}") from exc
    return milestone, baseline, acceptance, examples


def select_id(repo, head):
    if git(repo, "ls-tree", head, "--", BRIEF):
        return parse_brief(git(repo, "show", f"{head}:{BRIEF}"))[0]
    if not git(repo, "ls-tree", head, "--", PLAN_FILE):
        raise ValueError(
            f"Commit and push {PLAN_FILE} or {BRIEF} to the selected branch. It is missing at {head[:12]}."
        )
    raw = parse_json(git(repo, "show", f"{head}:{PLAN_FILE}"), PLAN_FILE)
    return identifier(raw.get("milestone") if isinstance(raw, dict) else None)


@dataclass
class Feature:
    milestone: str
    acceptance: dict
    body: str
    policy: dict
    checks: dict
    review: str

    @property
    def gaps(self):
        return sorted(
            self.acceptance.keys()
            - {
                key
                for c in self.checks.values()
                if c["origin"] == "independent"
                for key in c["covers"]
            }
        )

    @property
    def notes_path(self):
        return f"docs/implemented/{self.milestone}.md"

    @property
    def design(self):
        return self.body + "\n" + self.policy["context"]


def load_inputs(base, key, branch):
    if not (base / BRIEF).exists():
        return load_plan(base, pinned=True)
    if any((base / p).exists() for p in (STATE, LOG)):
        raise ValueError("Keep local progress untracked.")
    if not (base / BRIEF).is_file():
        raise ValueError(f"Expected a regular file at {BRIEF}.")
    raw = (base / BRIEF).read_bytes()
    milestone, baseline, acceptance, examples = parse_brief(raw)
    old = load_plan(base, pinned=True) if (base / PLAN_FILE).exists() else None
    if (old and (baseline == "none" or old.milestone != baseline)) or (
        not old and baseline != "none"
    ):
        raise ValueError(
            "Baseline must name the pinned distinct plan milestone, or none without a plan."
        )
    path = profile_path(key)
    if not path.is_file() or path.is_symlink():
        raise ValueError(
            f"From the target checkout run hybrid-coder profile --branch {shlex.quote(branch)} then review {path}."
        )
    policy = parse_json(path.read_bytes(), "profile")
    validate_policy(policy, key)
    checks = {}
    if old:
        for name, check in old.checks.items():
            if not (base / check["entrypoint"]).is_file():
                raise ValueError(f"Missing baseline check entrypoint for {name}.")
            checks["baseline-" + name] = dict(check, origin="regression", covers=[])
        policy["protect"] = list(
            set(policy["protect"])
            | set(old.design)
            | {
                c["entrypoint"]
                for c in old.checks.values()
                if c["entrypoint"] not in old.write_paths
            }
        )
        policy["protect"].sort()
    for i, reg in enumerate(policy["regressions"]):
        fields(reg, "path sha256 parent")
        if not isinstance(reg["path"], str):
            raise ValueError("Required regression pack path must be absolute.")
        file = Path(reg["path"])
        if not file.is_absolute() or not file.is_file() or sha(file.read_bytes()) != reg["sha256"]:
            raise ValueError(
                "Missing or changed required worker regression pack. Restore the approved file."
            )
        pack = parse_json(file.read_bytes(), "worker pack")
        fields(pack, "parent origin groups")
        if (
            pack["origin"] != "worker"
            or pack["parent"] != reg["parent"]
            or not isinstance(pack["groups"], dict)
            or not pack["groups"]
        ):
            raise ValueError("Wrong worker pack origin or parent.")
        for name, check in pack["groups"].items():
            if not name.startswith("worker-"):
                raise ValueError("Invalid development group in required pack.")
            identifier(name.removeprefix("worker-"))
            fields(check, "origin cases covers entrypoint")
            if (
                check["origin"] != "worker"
                or not isinstance(check["cases"], list)
                or not check["cases"]
            ):
                raise ValueError("Expected frozen worker cases.")
            for number, case in enumerate(check["cases"], 1):
                fields(
                    case,
                    "id args stdin exit stdout stderr "
                    + ("program" if isinstance(case, dict) and "program" in case else "entrypoint"),
                )
                entry = case.get("entrypoint", check["entrypoint"])
                if not allowed(policy, entry) or not (base / entry).is_file():
                    raise ValueError(
                        "Required development entrypoint missing or outside approved scope."
                    )
                cli_fixture(
                    dict(
                        entrypoint=entry,
                        cases=[
                            {k: v for k, v in case.items() if k not in ("program", "entrypoint")}
                        ],
                    )
                )
                if case["id"] != f"case-{number}" or (
                    "program" in case and not isinstance(case["program"], str)
                ):
                    raise ValueError("Invalid development test fixture.")
            checks[f"prior-{i}-{name}"] = dict(check, origin="regression", covers=[])
    for i, item in enumerate(policy["checks"]):
        fields(item, "fixture covers")
        spec = cli_fixture(item["fixture"])
        keys = distinct(item["covers"], identifier)
        if not set(keys) <= acceptance.keys():
            raise ValueError("Independent check maps to an unknown criterion.")
        checks[f"pack-{i + 1}"] = dict(spec, origin="independent", covers=keys)
    for i, spec in enumerate(examples):
        checks[f"example-{i + 1}"] = dict(
            spec, origin="independent" if policy["examples"] else "example"
        )
    for check in checks.values():
        if check["origin"] != "regression" and not allowed(policy, check["entrypoint"]):
            raise ValueError("Example or pack entrypoint outside approved scope.")
    feature = Feature(
        milestone, acceptance, raw.decode().replace("\r\n", "\n"), policy, checks, policy["review"]
    )
    if feature.gaps or re.search(
        r"\b(migrat\w*|upgrad\w*|destructive|permission\w*|drop table|new dependenc\w*|delet\w*)\b",
        feature.design,
        re.I,
    ):
        feature.review = "targeted"
    return feature
