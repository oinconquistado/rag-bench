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


def fingerprint() -> str:
    """sha256 over every prompt file, by name: changes whenever any prompt changes."""
    digest = hashlib.sha256()
    for path in sorted(resources.files(__package__).iterdir(), key=lambda p: p.name):
        if path.name.endswith(".txt"):
            digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()
