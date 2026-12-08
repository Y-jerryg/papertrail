"""Search the repository for secrets before it is made public (build step 16, part C).

Where it searches:

- every tracked file as it is in the working tree, in the main worktree and in every linked worktree;
- the whole Git history of every ref (``git log --all -p``): added and removed lines and commit messages;
- every object in the object database, unreachable ones included (``git cat-file --batch-all-objects``),
  so that nothing the history walk does not show is missed;
- the ``runs/`` folder (git-ignored, but it is what would be zipped or copied).

Git is run with fixed settings, so that the user's own Git configuration cannot change what is shown.
Files that are UTF-16 text (what PowerShell's ``>`` writes) are decoded before they are searched.

What it searches for:

- the secrets of ``.env``: every ``NAME=value`` whose name contains KEY, TOKEN, SECRET, PASSWORD or
  PASSCODE, including assignments that are commented out or repeated, every line of a multi-line value,
  and the value of the same name in the process environment when it differs (the app lets the
  environment win over ``.env``). A value of 12 characters or more is searched anywhere; a shorter one
  only where it is assigned to its own name, because it would match by chance elsewhere;
- the generic shape of an OpenAI key (``sk-`` followed by a long run of key characters, with a digit);
- an assignment ``SOMETHING_API_KEY=<value>`` with a key-like value (letters and digits, 16 or more).

The values are read into memory and compared there. They are never written anywhere, put on a command
line or printed, whole or in part. Only locations are reported: the scope, file, commit and line, the
variable name or shape that matched, and notes. A file name that contains part of a secret is withheld.
A ``.env`` line that is not a plain ``NAME=value`` is reported by its line number only, because its text
might be the secret itself.

Exit codes: 0 nothing found and everything was searched; 1 something found; 2 the search failed;
3 nothing found, but part of ``.env`` could not be searched (the output says which lines).

Run from the repository root:  uv run python scripts/check_secrets.py
"""

from __future__ import annotations

import argparse
import codecs
import io
import os
import re
import subprocess
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|PASSCODE", re.IGNORECASE)
VALID_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
# Names are printed only when .env.example (a tracked, public file) has them. Any other name is called by its
# line number: a mistyped .env line can put part of a value into what the parser takes for the name.
EXAMPLE_NAME = re.compile(r"^[#\s]*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=", re.MULTILINE)
COMMENT_ASSIGNMENT = re.compile(
    r"(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|PASSCODE)[A-Za-z0-9_]*)"
    r"\s*[=:]\s*[\"']?([^\s\"'#]+)",
    re.IGNORECASE,
)
KEYLIKE_TOKEN = re.compile(r"[A-Za-z0-9_\-+/=.]{16,}")
MIN_PLAIN_LENGTH = 12  # shorter values would match by chance all over the history
MIN_FRAGMENT_VALUE = 4  # a value at least this long is never shown inside a file name
FRAGMENT = 6  # a file name holding this many characters of a secret in a row is withheld
# Prefixes every key of a kind starts with: a piece lying wholly inside one says nothing about the key.
PUBLIC_PREFIXES = (b"sk-proj-", b"sk-svcacct-", b"sk-admin-", b"sk-")
OPENAI_SHAPE = re.compile(
    rb"(?:(?<![A-Za-z0-9_\-])|(?<=\\[nrt])|(?<=%[0-9A-Fa-f]{2}))sk-(?:proj-|svcacct-|admin-)?[A-Za-z0-9_\-]{20,}"
)
ASSIGNMENT_SHAPE = re.compile(rb"[A-Za-z0-9_]*_API_KEY[\"']?\s*[=:]\s*[\"']?([A-Za-z0-9_\-.]{16,})")
PLACEHOLDER_WORDS = (b"xxxx", b"test", b"fake", b"example", b"dummy", b"your", b"redacted", b"0000", b"abcd")
HUNK = re.compile(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
COMMIT_MARK = b"\x00"
MESSAGE_END = b"\x00END"
SHAPE_OPENAI = "openai-key-shape"
SHAPE_ASSIGNMENT = "api-key-assignment"
GIT_SETTINGS = (
    "core.quotePath=false",
    "diff.suppressBlankEmpty=false",
    "diff.noprefix=false",
    "diff.mnemonicPrefix=false",
    "diff.relative=false",
    "log.showRoot=true",
    "log.showSignature=false",
    "i18n.logOutputEncoding=UTF-8",
    "color.ui=never",
)


class SearchError(Exception):
    """A failure whose message is safe to print (it never contains a searched value)."""


@dataclass(frozen=True)
class Hit:
    scope: str
    kind: str  # the variable's label, or the name of a generic shape
    path: str
    line: int | None = None
    commit: str | None = None
    note: str = ""

    def describe(self) -> str:
        where = self.path if self.line is None else f"{self.path}:{self.line}"
        commit = f"commit {self.commit}  " if self.commit else ""
        note = f"  ({self.note})" if self.note else ""
        return f"  {commit}{where}  {self.kind}{note}"


@dataclass
class Secrets:
    plain: list[tuple[str, str, bytes]] = field(default_factory=list)  # label, note, value
    assigned: list[tuple[str, str, re.Pattern[bytes]]] = field(default_factory=list)  # label, note, pattern
    fragments: dict[bytes, str] = field(default_factory=dict)  # piece of a value -> its label
    searched: list[str] = field(default_factory=list)  # one line per searched value, labels only
    not_searched: list[str] = field(default_factory=list)  # one line per secret entry left out
    incomplete: list[str] = field(default_factory=list)  # entries that make a clean result incomplete


def looks_like_placeholder(token: bytes) -> bool:
    lowered = token.lower()
    return any(word in lowered for word in PLACEHOLDER_WORDS) or len(set(token)) < 8


def has_letter_and_digit(token: bytes) -> bool:
    return any(chr(c).isalpha() for c in token) and any(chr(c).isdigit() for c in token)


def overlaps(span: tuple[int, int], spans: list[tuple[int, int]]) -> bool:
    return any(span[0] < end and start < span[1] for start, end in spans)


class Matcher:
    """Finds the secret values and the generic shapes in a piece of text; reports nothing of the text."""

    def __init__(self, secrets: Secrets) -> None:
        self.secrets = secrets
        self._withheld: dict[str, int] = {}

    def find(self, text: bytes) -> list[tuple[str, str]]:
        found: list[tuple[str, str]] = []
        spans: list[tuple[int, int]] = []
        for label, note, value in self.secrets.plain:
            start = text.find(value)
            if start >= 0:
                found.append((label, note))
            while start >= 0:
                spans.append((start, start + len(value)))
                start = text.find(value, start + 1)
        for label, note, pattern in self.secrets.assigned:
            for match in pattern.finditer(text):
                found.append((label, note))
                spans.append(match.span())
        for kind, pattern, group in (
            (SHAPE_OPENAI, OPENAI_SHAPE, 0),
            (SHAPE_ASSIGNMENT, ASSIGNMENT_SHAPE, 1),
        ):
            for match in pattern.finditer(text):
                token = match.group(group)
                if not has_letter_and_digit(token) or overlaps(match.span(group), spans):
                    continue  # not key-like, or already reported under the variable's own label
                owner = self.fragment_owner(token)
                if owner is not None:  # part of a known value: no verdict computed from its characters
                    found.append((owner, f"{kind}: contains part of this value"))
                    continue
                verdict = (
                    "looks like a placeholder" if looks_like_placeholder(token) else "does not look like one"
                )
                found.append((kind, f"not a value from .env; {verdict}"))
        return list(dict.fromkeys(found))

    def fragment_owner(self, data: bytes) -> str | None:
        for fragment, label in self.secrets.fragments.items():
            if fragment in data:
                return label
        return None

    def shown(self, path: str) -> str:
        """The path as printed: withheld when it holds part of a secret."""
        if self.fragment_owner(path.encode("utf-8", errors="replace")) is None:
            return path
        number = self._withheld.setdefault(path, len(self._withheld) + 1)
        return f"<file name withheld #{number}: it contains part of a secret>"

    def path_hits(self, scope: str, path: str, commit: str | None = None) -> list[Hit]:
        shown = self.shown(path)
        findings = self.find(path.encode("utf-8", errors="replace"))
        if shown != path and not findings:
            owner = self.fragment_owner(path.encode("utf-8", errors="replace")) or "(part of a secret)"
            findings = [(owner, "contains part of this value")]
        return [Hit(scope, kind, shown, None, commit, f"in the file name; {note}") for kind, note in findings]


# ---------------------------------------------------------------- reading .env


def bindings(text: str) -> Iterator:
    from dotenv.parser import parse_stream

    yield from parse_stream(io.StringIO(text))


def entry_line(binding) -> int:
    """The line an entry starts on (python-dotenv counts from the blank lines in front of it)."""
    text = binding.original.string
    return binding.original.line + text[: len(text) - len(text.lstrip())].count("\n")


def assignment_pattern(name: str, value: bytes) -> re.Pattern[bytes]:
    quoted = re.escape(name.encode("ascii"))
    return re.compile(
        rb"(?<![A-Za-z0-9_])"
        + quoted
        + rb"[\"']?\s*[=:]\s*[\"']?"
        + re.escape(value)
        + rb"(?![A-Za-z0-9_\-])"
    )


def add_value(secrets: Secrets, name: str | None, label: str, value: str, source: str) -> None:
    lines = [line.strip() for line in value.splitlines() if line.strip()]
    multi = len(lines) > 1
    for number, line in enumerate(lines, start=1):
        data = line.encode("utf-8")
        part = f"line {number} of a multi-line value " if multi else "value "
        public = next((len(prefix) for prefix in PUBLIC_PREFIXES if data.startswith(prefix)), 0)
        if len(data) >= FRAGMENT:
            for i in range(len(data) - FRAGMENT + 1):
                if i + FRAGMENT > public:  # skip pieces wholly inside a public prefix such as sk-proj-
                    secrets.fragments.setdefault(data[i : i + FRAGMENT], label)
        elif len(data) >= MIN_FRAGMENT_VALUE:
            secrets.fragments.setdefault(data, label)
        if len(data) >= MIN_PLAIN_LENGTH:
            note = f"{part}from {source}"
            if all((n, v) != (label, data) for n, _note, v in secrets.plain):
                secrets.plain.append((label, note, data))
                secrets.searched.append(f"{label} ({note})")
        elif not multi and name:
            note = f"short {part}from {source}, searched only where it is assigned to its name"
            secrets.assigned.append((label, note, assignment_pattern(name, data)))
            secrets.searched.append(f"{label} ({note})")
        else:
            secrets.not_searched.append(
                f"{label}: line {number} of a multi-line value from {source} is short"
            )
            secrets.incomplete.append(f"{label}: a short line of a multi-line value")


def example_names(example_path: Path) -> set[str]:
    if not example_path.is_file():
        return set()
    text = example_path.read_text(encoding="utf-8")
    return {name for name in EXAMPLE_NAME.findall(text) if SECRET_NAME.search(name)}


def malformed(secrets: Secrets, line: int, why: str) -> None:
    secrets.not_searched.append(f".env line {line}: {why} (its text is not shown)")
    secrets.incomplete.append(f".env line {line}")


def read_comment(secrets: Secrets, text: str, line: int, label_of) -> None:
    """Old values on a commented-out line: assignments to secret names, and key-like tokens."""
    used: list[tuple[int, int]] = []
    for match in COMMENT_ASSIGNMENT.finditer(text):
        name, value = match.group(1), match.group(2)
        if SECRET_NAME.search(name) and any(c.isalnum() for c in value):
            add_value(
                secrets, name, label_of(name, line), value, f"a commented-out line of .env (line {line})"
            )
            used.append(match.span())
    for match in KEYLIKE_TOKEN.finditer(text):
        token = match.group(0).encode("utf-8")
        if not overlaps(match.span(), used) and has_letter_and_digit(token):
            label = f"a key-like token on commented-out .env line {line}"
            add_value(secrets, None, label, match.group(0), "a commented-out line of .env")


def load_secrets(env_path: Path, example_path: Path) -> Secrets:
    secrets = Secrets()
    known = example_names(example_path)
    labels: dict[str, str] = {}
    names: set[str] = set(known)
    env_values: dict[str, set[str]] = {}

    def label_of(name: str, line: int | None) -> str:
        if name in known:
            return name
        return labels.setdefault(name, f"the .env entry on line {line}")

    if not env_path.is_file():
        secrets.not_searched.append(
            f"{env_path.name}: not found, so only the environment and the shapes count"
        )
    else:
        for binding in bindings(env_path.read_text(encoding="utf-8")):
            line = entry_line(binding)
            if binding.error:
                malformed(secrets, line, "could not be parsed")
                continue
            if binding.key is None:  # a blank line or a comment
                text = binding.original.string.strip()
                if text.startswith("#"):
                    read_comment(secrets, text.lstrip("#"), line, label_of)
                continue
            if binding.value is None or not VALID_NAME.match(binding.key):
                malformed(secrets, line, "not of the form NAME=value")  # the "name" may hold the secret
                continue
            if not SECRET_NAME.search(binding.key):
                continue
            names.add(binding.key)
            label = label_of(binding.key, line)
            if not binding.value.strip():
                secrets.not_searched.append(f"{label}: empty in .env")
                continue
            if not any(c.isalnum() for c in binding.value):
                malformed(secrets, line, "a value with no letter or digit")  # e.g. NAME_value==
                continue
            env_values.setdefault(binding.key, set()).add(binding.value)
            add_value(secrets, binding.key, label, binding.value, ".env")
    for name in sorted(names):
        value = os.environ.get(name)
        if value and value.strip() and value not in env_values.get(name, set()):
            add_value(secrets, name, label_of(name, None), value, "the environment")
    return secrets


# ---------------------------------------------------------------- running git


def git_command(repo: Path, *args: str) -> list[str]:
    settings = [part for setting in GIT_SETTINGS for part in ("-c", setting)]
    return ["git", "-C", str(repo), *settings, *args]


def run_git(repo: Path, *args: str) -> bytes:
    result = subprocess.run(git_command(repo, *args), capture_output=True, check=False)
    if result.returncode != 0:
        raise SearchError(f"git {args[0]} failed with exit code {result.returncode}")
    return result.stdout


def stream_git(repo: Path, *args: str) -> Iterator[bytes]:
    process = subprocess.Popen(git_command(repo, *args), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    assert process.stdout is not None
    yield from process.stdout
    if process.wait() != 0:
        raise SearchError(f"git {args[0]} failed with exit code {process.returncode}")


# ---------------------------------------------------------------- reading content


def views(content: bytes) -> list[tuple[str, bytes]]:
    """The content as bytes, plus its decoded form when it is UTF-16 text."""
    found = [("", content)]
    if content.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        found.append(("UTF-16 text", content.decode("utf-16", errors="replace").encode("utf-8")))
    elif len(content) >= 4 and content.count(b"\x00") * 4 >= len(content):
        for encoding in ("utf-16-le", "utf-16-be"):
            found.append(("UTF-16 text", content.decode(encoding, errors="replace").encode("utf-8")))
    return found


def content_hits(
    matcher: Matcher, scope: str, shown: str, content: bytes, commit: str | None = None
) -> list[Hit]:
    hits: list[Hit] = []
    for label, view in views(content):
        for number, line in enumerate(view.split(b"\n"), start=1):
            for kind, note in matcher.find(line):
                full = f"{note}; {label}" if label else note
                hits.append(Hit(scope, kind, shown, number, commit, full))
    return list(dict.fromkeys(hits))


# ---------------------------------------------------------------- the four scopes


def worktrees(repo: Path) -> list[Path]:
    found = []
    for line in run_git(repo, "worktree", "list", "--porcelain").split(b"\n"):
        if line.startswith(b"worktree "):
            path = Path(line[len(b"worktree ") :].decode("utf-8", errors="replace"))
            if path.is_dir():
                found.append(path)
    return found or [repo]


def scan_tracked(root: Path, matcher: Matcher, scope: str) -> tuple[str, list[Hit]]:
    raw_paths = [p for p in run_git(root, "ls-files", "-z").split(b"\x00") if p]
    hits: list[Hit] = []
    missing = undecodable = 0
    for raw_path in raw_paths:
        try:
            path = raw_path.decode("utf-8")
        except UnicodeDecodeError:
            undecodable += 1
            continue
        file = root / path
        if not file.is_file():
            missing += 1  # deleted in the working tree; its content is covered by the history and objects
            continue
        hits.extend(matcher.path_hits(scope, path))
        hits.extend(content_hits(matcher, scope, matcher.shown(path), file.read_bytes()))
    extra = []
    if missing:
        extra.append(f"{missing} tracked but deleted in the working tree")
    if undecodable:
        extra.append(f"{undecodable} with a file name that is not UTF-8, not read")
    detail = f"{len(raw_paths)} file(s)" + (f" ({'; '.join(extra)})" if extra else "")
    return detail, hits


def unquote_path(raw: bytes) -> str | None:
    """A path from a ``---`` or ``+++`` line: None for /dev/null, prefix and C quoting removed."""
    if raw.endswith(b"\t"):
        raw = raw[:-1]  # git ends the line with a tab when the path has a space in it
    if raw == b"/dev/null":
        return None
    if raw.startswith(b'"') and raw.endswith(b'"'):
        raw = codecs.escape_decode(raw[1:-1])[0]
    text = raw.decode("utf-8", errors="replace")
    return text[2:] if text[:2] in ("a/", "b/") else text


def scan_history(repo: Path, matcher: Matcher) -> tuple[str, list[Hit]]:
    lines = stream_git(
        repo,
        "log",
        "--all",
        "--root",
        "--diff-merges=first-parent",
        "-p",
        "--text",
        "--no-color",
        "--no-ext-diff",
        "--no-textconv",
        "--no-renames",
        "--src-prefix=a/",
        "--dst-prefix=b/",
        "--format=%x00%H%n%B%n%x00END",
    )
    scope = "git history"
    hits: list[Hit] = []
    commits = 0
    commit = ""
    mode = "between"  # between, message, header, hunk
    old_path: str | None = None
    new_path: str | None = None
    path = ""
    message_line = old_line = new_line = old_left = new_left = 0
    seen_paths: set[tuple[str, str]] = set()

    def record(text: bytes, number: int, side: str) -> None:
        for kind, note in matcher.find(text):
            full = f"{side}; {note}" if side else note
            hits.append(Hit(scope, kind, matcher.shown(path), number, commit[:12], full))

    for raw in lines:
        line = raw[:-1] if raw.endswith(b"\n") else raw
        line = line[:-1] if line.endswith(b"\r") else line
        if mode == "hunk":
            marker = line[:1]
            if marker == b"\\":
                continue  # "\ No newline at end of file"
            if marker == b"+":
                record(line[1:], new_line, "added")
                new_line += 1
                new_left -= 1
            elif marker == b"-":
                record(line[1:], old_line, "removed")
                old_line += 1
                old_left -= 1
            else:  # context, or an empty context line
                old_line += 1
                new_line += 1
                old_left -= 1
                new_left -= 1
            if old_left <= 0 and new_left <= 0:
                mode = "header"
            continue
        if line.startswith(COMMIT_MARK):
            if line == MESSAGE_END:
                mode = "between"
            else:
                commit = line[1:].decode("ascii", errors="replace")
                commits += 1
                mode, message_line = "message", 0
            continue
        if mode == "message":
            message_line += 1
            path = "(commit message)"
            record(line, message_line, "")
            continue
        if line.startswith(b"diff --git "):
            mode, old_path, new_path = "header", None, None
            header = line.decode("utf-8", errors="replace")
            marker_at = header.rfind(" b/")
            path = header[marker_at + 3 :] if marker_at >= 0 else header
            if (commit, path) not in seen_paths:
                seen_paths.add((commit, path))
                hits.extend(matcher.path_hits(scope, path, commit[:12]))
            continue
        if line.startswith(b"--- "):
            old_path = unquote_path(line[4:])
            continue
        if line.startswith(b"+++ "):
            new_path = unquote_path(line[4:])
            continue
        hunk = HUNK.match(line)
        if hunk:
            path = new_path or old_path or path
            if (commit, path) not in seen_paths:
                seen_paths.add((commit, path))
                hits.extend(matcher.path_hits(scope, path, commit[:12]))
            old_line, new_line = int(hunk.group(1)), int(hunk.group(3))
            old_left = int(hunk.group(2)) if hunk.group(2) is not None else 1
            new_left = int(hunk.group(4)) if hunk.group(4) is not None else 1
            mode = "hunk" if old_left > 0 or new_left > 0 else "header"
    return f"{commits} commit(s) on all refs, log -p --all", list(dict.fromkeys(hits))


def read_objects(stream: Iterable[bytes]) -> Iterator[tuple[str, str, bytes]]:
    """``(object id, type, content)`` from the output of ``git cat-file --batch``."""
    buffer = b"".join(stream)
    position = 0
    while position < len(buffer):
        end = buffer.index(b"\n", position)
        object_id, object_type, size = buffer[position:end].split(b" ")
        start = end + 1
        stop = start + int(size)
        yield object_id.decode("ascii"), object_type.decode("ascii"), buffer[start:stop]
        position = stop + 1  # the newline after every object's content


def scan_objects(repo: Path, matcher: Matcher) -> tuple[str, list[Hit]]:
    count = 0
    hits: list[Hit] = []
    stream = stream_git(repo, "cat-file", "--batch-all-objects", "--batch", "--unordered")
    for object_id, object_type, content in read_objects(stream):
        count += 1
        where = f"{object_type} {object_id[:12]}"
        hits.extend(content_hits(matcher, "git objects", where, content))
        owner = matcher.fragment_owner(content) if object_type == "tree" else None
        if owner is not None:
            hits.append(
                Hit("git objects", owner, where, None, None, "a file name in this tree holds part of it")
            )
    return f"{count} object(s), unreachable ones included", hits


def scan_folder(folder: Path, root: Path, matcher: Matcher) -> tuple[str, list[Hit]]:
    if not folder.is_dir():
        return "0 file(s) (no such folder)", []
    count = 0
    hits: list[Hit] = []
    scope = f"{folder.name}/"
    for directory, _subdirectories, files in os.walk(folder):
        for name in files:
            file = Path(directory) / name
            if file.is_symlink() or not file.is_file():
                continue
            count += 1
            path = file.relative_to(root).as_posix() if file.is_relative_to(root) else file.as_posix()
            hits.extend(matcher.path_hits(scope, path))
            hits.extend(content_hits(matcher, scope, matcher.shown(path), file.read_bytes()))
    return f"{count} file(s)", hits


# ---------------------------------------------------------------- the command


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--repo", type=Path, default=REPO, help="repository root (default: this repository)")
    parser.add_argument("--env", type=Path, default=None, help="the .env file (default: <repo>/.env)")
    parser.add_argument("--runs", type=Path, default=None, help="the runs folder (default: <repo>/runs)")
    return parser.parse_args(argv)


def search(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    secrets = load_secrets(args.env or repo / ".env", repo / ".env.example")
    matcher = Matcher(secrets)
    print(
        f"Searching for {len(secrets.searched)} secret value(s) and two generic shapes "
        f"({SHAPE_OPENAI}, {SHAPE_ASSIGNMENT}). Values stay in memory and are never printed."
    )
    for line in secrets.searched:
        print(f"  searched: {line}")
    for line in secrets.not_searched:
        print(f"  not searched: {line}")
    scopes: list[tuple[str, object]] = []
    for number, tree in enumerate(worktrees(repo)):
        title = (
            "tracked files"
            if tree.resolve() == repo
            else f"tracked files, worktree {number}: {matcher.shown(str(tree))}"
        )
        scopes.append((title, lambda tree=tree, title=title: scan_tracked(tree, matcher, title)))
    scopes += [
        ("git history", lambda: scan_history(repo, matcher)),
        ("git objects", lambda: scan_objects(repo, matcher)),
        ("runs/", lambda: scan_folder(args.runs or repo / "runs", repo, matcher)),
    ]
    total = 0
    for title, scan in scopes:
        detail, hits = scan()  # type: ignore[operator]
        total += len(hits)
        print(f"[{title}] {detail}: {len(hits)} hit(s)")
        for hit in hits:
            print(hit.describe())
    if total:
        print(f"Result: {total} hit(s). Nothing that matched was printed; open the locations above yourself.")
        return 1
    if secrets.incomplete:
        print(f"Result: nothing found, but {len(secrets.incomplete)} .env entr(y/ies) could not be searched.")
        return 3
    print("Result: nothing found.")
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = parse_args(argv)
    try:
        return search(args)
    except SearchError as error:
        print(f"Search failed: {error}")
    except KeyboardInterrupt:
        print("Search interrupted.")
    except Exception as error:  # noqa: BLE001 - print the type only, never a message that could hold a value
        print(f"Search failed: {type(error).__name__}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
