"""Prompt files: versioned with the code and part of the measurement hash.

Templates use `$name` placeholders (string.Template), so text with braces is safe.
"""

import hashlib
from importlib import resources
from string import Template


def load(name: str) -> str:
    return resources.files(__package__).joinpath(f"{name}.txt").read_text(encoding="utf-8")


def render(name: str, **values: str) -> str:
    return Template(load(name)).substitute(values)


def fingerprint(prefix: str = "") -> str:
    """sha256 over every prompt file whose name starts with `prefix`, by name: changes
    whenever one of them changes. `judge_` names the judge's prompts."""
    digest = hashlib.sha256()
    for path in sorted(resources.files(__package__).iterdir(), key=lambda p: p.name):
        if path.name.endswith(".txt") and path.name.startswith(prefix):
            digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()
