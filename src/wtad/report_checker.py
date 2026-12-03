"""Verify tagged numeric literals in Markdown and LaTeX report sources."""

from decimal import Decimal, ROUND_HALF_UP, localcontext
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import unquote

from .config import PROJECT_ROOT
from .pass1_state import read_json
from .results_manifest import MANIFEST, artifacts

NUMBER = re.compile(
    r"(?<![\w.])(?:[+\-−])?(?:(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?|\.[0-9]+)"
    r"(?:[eE][+\-]?[0-9]+)?(?!\w|\.[0-9])"
)
KEY = r"[^.\s{}|]+(?:\.[^.\s{}|]+)+"
MARKER = re.compile(
    rf"\{{\{{res:(?P<md>{KEY})(?:\|(?P<md_digits>[0-9]+))?\}}\}}"
    rf"|\\res\{{(?P<tex>{KEY})(?:\|(?P<tex_digits>[0-9]+))?\}}"
)
DIRECTIVE = re.compile(r"^[ \t]*(?:<!-- res-round:\s*([0-9]+)\s*-->|%\s*res-round:\s*([0-9]+))[ \t]*$",
                       flags=re.MULTILINE)
MARKER_START = re.compile(r"\{\{res:|\\res\{")
LITERAL_SUFFIX = re.compile(r"(?:\\?%|\*{1,2}|_|[ \t]+pp)*[ \t]*")


def _verify_inventory(project):
    path = project / MANIFEST
    if not path.is_file():
        raise ValueError("Missing results/MANIFEST.json. Run python -m wtad results-manifest.")
    manifest = read_json(path)
    if manifest.get("schema_version") != 1:
        raise ValueError("Unsupported results manifest schema.")
    files = artifacts(project)
    entries = manifest["artifacts"]
    issues = [f"stale artifact (missing file): {name}" for name in sorted(entries.keys() - files.keys())]
    payloads = {}
    for name, file in files.items():
        if name not in entries:
            issues.append(f"unmanifested artifact: {name}")
            continue
        content = file.read_bytes()
        if sha256(content).hexdigest() != entries[name]["sha256"]:
            issues.append(f"stale artifact (SHA-256 mismatch): {name}")
        elif name.startswith("results/"):
            payloads[file.stem] = json.loads(content, parse_float=Decimal)
    return payloads, issues


def _numbers(value, path):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from _numbers(child, f"{path}.{key}")
    elif isinstance(value, list):
        for i, child in enumerate(value):
            yield from _numbers(child, f"{path}.{i}")
    elif type(value) in (int, Decimal):
        yield Decimal(value), path


def _resolve(payloads, key):
    value = payloads
    for part in map(unquote, key.split(".")):
        if isinstance(value, list) and part.isdecimal():
            value = value[int(part)]
        elif isinstance(value, dict):
            value = value[part]
        else:
            raise ValueError("path continues past a scalar")
    if type(value) not in (int, Decimal):
        raise ValueError("value is not numeric")
    return Decimal(value)


def _decimal(literal):
    return Decimal(literal.replace(",", "").replace("−", "-"))


def _round(number, digits):
    with localcontext() as context:
        context.prec = max(28, number.adjusted() + digits + 2, len(number.as_tuple().digits))
        return number.quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)


def _precision(value):
    digits = int(value)
    if not 0 <= digits <= 12:
        raise ValueError("Rounding must be from 0 to 12 decimal places.")
    return digits


def check_report(report: Path, project=PROJECT_ROOT):
    if report.suffix.lower() not in {".md", ".tex"}:
        raise ValueError("Expected a .md or .tex report source.")
    payloads, issues = _verify_inventory(project)
    if issues:
        return 0, issues
    source = report.read_text(encoding="utf-8-sig")
    directives = list(DIRECTIVE.finditer(source))
    if len(directives) > 1:
        raise ValueError("Supply at most one res-round directive.")
    default = _precision(directives[0][1] or directives[0][2]) if directives else None
    source = DIRECTIVE.sub("", source)
    markers = list(MARKER.finditer(source))
    marker_starts = {marker.start() for marker in markers}
    for start in MARKER_START.finditer(source):
        if start.start() not in marker_starts:
            issues.append(f"line {source.count(chr(10), 0, start.start()) + 1}: malformed result marker")
    literals = list(NUMBER.finditer(MARKER.sub(lambda match: " " * len(match[0]), source)))
    tagged = set()
    cursor = 0
    for marker in markers:
        while cursor < len(literals) and literals[cursor].end() <= marker.start():
            cursor += 1
        literal = literals[cursor - 1] if cursor else None
        line = source.count("\n", 0, marker.start()) + 1
        key = marker["md"] or marker["tex"]
        if (literal is None or literal.start() in tagged
                or LITERAL_SUFFIX.fullmatch(source[literal.end():marker.start()]) is None):
            issues.append(f"line {line}: {key} must follow its numeric literal")
            continue
        tagged.add(literal.start())
        digits = marker["md_digits"] or marker["tex_digits"]
        if digits is None and default is None:
            issues.append(f"line {line}: {key} needs a res-round directive or per-marker precision")
            continue
        digits = _precision(digits) if digits is not None else default
        try:
            expected = _round(_resolve(payloads, key), digits)
        except (IndexError, KeyError, ValueError) as error:
            issues.append(f"line {line}: cannot resolve {key} ({error})")
            continue
        if _decimal(literal[0]) != expected:
            issues.append(f"line {line}: {key} reports {literal[0]}, expected {expected:f}")

    all_numbers = [(value, path) for stem, payload in payloads.items()
                   for value, path in _numbers(payload, stem)]
    indices = {}
    for literal in literals:
        if literal.start() in tagged:
            continue
        value = _decimal(literal[0])
        digits = -value.as_tuple().exponent
        rounding = digits if 0 < digits <= 12 or (digits == 0 and default == 0) else None
        if rounding not in indices:
            indices[rounding] = {}
            for number, key in all_numbers:
                displayed = _round(number, rounding) if rounding is not None else number
                examples = indices[rounding].setdefault(displayed, [])
                if len(examples) < 3:
                    examples.append(key)
        matches = indices[rounding].get(value)
        if matches:
            line = source.count("\n", 0, literal.start()) + 1
            issues.append(f"warning line {line}: untagged result number {literal[0]} ({', '.join(matches)})")
    return len(markers), issues
