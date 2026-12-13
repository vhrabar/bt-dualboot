#!/usr/bin/env python3
"""Commit-msg hook: the subject line must be a conventional commit

`type(scope): subject`, the scope is optional, kind of `fix(sync): match devices by (adapter, MAC, key kind) #42`.
"""

import re
import sys
from pathlib import Path

TYPES = (
    "feat",
    "fix",
    "docs",
    "style",
    "refactor",
    "perf",
    "test",
    "build",
    "ci",
    "chore",
    "release",
    "revert",
)
MAX_SUBJECT = 100

SUBJECT_RE = re.compile(rf"^(?:{'|'.join(TYPES)})(?:\([^()\r\n]+\))?!?: \S")
GENERATED = ("Merge ", "Revert ", "fixup! ", "squash! ", "amend! ")


def problems(message):
    """
    Args:
        message (str): the whole message as git hands it to the hook, comments included

    Returns:
        list<str>: one sentence per problem, empty when the message is fine
    """
    lines = [line for line in message.splitlines() if not line.startswith("#")]
    while lines and not lines[0].strip():
        lines.pop(0)
    if not lines:
        return ["the commit message is empty"]

    subject = lines[0]
    if subject.startswith(GENERATED):
        return []

    found = []
    if not SUBJECT_RE.match(subject):
        found.append(
            f"the subject must look like 'type(scope): what changed', type one of: {', '.join(TYPES)}"
        )
    if len(subject) > MAX_SUBJECT:
        found.append(f"the subject has {len(subject)} characters, keep it to {MAX_SUBJECT} or fewer")
    if subject.rstrip() != subject:
        found.append("the subject ends in whitespace")
    if subject.endswith("."):
        found.append("the subject ends in a period")
    if len(lines) > 1 and lines[1].strip():
        found.append("leave a blank line between the subject and the body")
    return found


def main(argv):
    if len(argv) != 2:
        print("usage: commit_msg.py MESSAGE_FILE", file=sys.stderr)
        return 2

    found = problems(Path(argv[1]).read_text(encoding="utf-8"))
    if not found:
        return 0

    print("Commit message rejected:", file=sys.stderr)
    for problem in found:
        print(f"  - {problem}", file=sys.stderr)
    print("Example: fix(sync): match devices by (adapter, MAC, key kind) #42", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
