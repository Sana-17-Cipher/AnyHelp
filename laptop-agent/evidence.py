"""Bounded project inspection and task evidence for the laptop agent."""
import hashlib
import os
import re
from pathlib import Path
from diagnosis import LABELS

SKIP = {"node_modules", "dist", "vendor", "target", "build", "__pycache__", "venv", "coverage"}
SENSITIVE = re.compile(r"secret|token|password|credential|private|config|authkey|keystore", re.I)
EXTENSIONS = set(".py .js .ts .tsx .jsx .rs .go .java .kt .dart .cs .cpp .c .css .html .vue .rb .php .md .txt .json .toml .sql .yaml".split())
FRAMEWORKS = re.compile(r"\b(react|next|fastapi|flask|django|express|vue|pytest|jest|flutter|vite|angular)\b", re.I)


def inspect(root, request=None):
    root = Path(root).resolve()
    result = {}
    remaining = 16 * 1024 * 1024
    visited = 0
    partial = False
    def mark_partial(_):
        nonlocal partial
        partial = True

    if not root.is_dir():
        raise OSError("Project folder unavailable")
    for folder, dirs, files in os.walk(root, onerror=mark_partial):
        visited += 1
        if visited > 1500:
            partial = True
            break
        parent = Path(folder)
        allowed = []
        for d in sorted(dirs):
            if d.startswith(".") or d.lower() in SKIP or SENSITIVE.search(d):
                continue
            try:
                child = parent / d
                if child.resolve() == child and not child.is_symlink():
                    allowed.append(d)
            except (OSError, RuntimeError):
                partial = True
        dirs[:] = allowed
        for name in sorted(files):
            visited += 1
            if visited > 1500:
                partial = True
                break
            path = parent / name
            if name.startswith(".") or SENSITIVE.search(name) or path.suffix.lower() not in EXTENSIONS:
                continue
            try:
                if path.resolve() != path or not path.is_file() or path.stat().st_nlink > 1:
                    continue
                size = path.stat().st_size
                if size > min(remaining, 512000):
                    partial = True
                    continue
                with path.open("rb") as stream:
                    data = stream.read(size + 1)
                remaining -= len(data)
                rel = path.relative_to(root).as_posix()
                if request is None:
                    result[rel] = hashlib.sha256(data).digest()
                else:
                    text = data[:32000].decode("utf8", "ignore")
                    result[rel] = sorted(set(x.lower() for x in FRAMEWORKS.findall(text)))
            except (OSError, RuntimeError):
                partial = True
        if visited > 1500:
            break
    if request is None:
        return result, partial
    words = set(re.findall(r"[a-z0-9]{3,}", request.lower()))
    def relevance(name):
        return -len(words.intersection(re.findall(r"[a-z0-9]+", name.lower()))), name
    return {"files": sorted(result, key=relevance)[:35],
            "framework_hints": sorted({v for values in result.values() for v in values}),
            "partial": partial or len(result) > 35}


def changes(before, after):
    old, new = before[0], after[0]
    rows = []
    for name in sorted(old.keys() | new.keys()):
        if old.get(name) != new.get(name):
            kind = "Added" if name not in old else "Removed" if name not in new else "Modified"
            rows.append(f"{kind} {name}")
    return {"files": rows[:30], "partial": before[1] or after[1] or len(rows) > 30}


HINTS = [
    (r"ModuleNotFoundError|cannot find module|ERR_MODULE_NOT_FOUND|unresolved import|cannot find package", "Dependency missing. Check the import path and installed packages."),
    (r"PermissionError|EACCES|access denied", "Access denied. Check project permissions."),
    (r"SyntaxError|unexpected token|error TS\d+|error CS\d+|error\[E\d+\]|cannot find symbol", "Compilation failed. Check syntax, imports and types."),
    (r"TimeoutError|ETIMEDOUT|ConnectionError|ECONNREFUSED", "Connection or timeout error. Check service availability."),
    (r"FileNotFoundError|ENOENT", "Missing file. Check the working directory and path."),
    (r"NullPointerException|TypeError|undefined is not|NullReferenceException", "Invalid value. Check types and missing fields."),
    (r"assertionerror|tests failed|FAILURES!!!|BUILD FAILED", "A check failed. Inspect the first failing assertion or build step."),
]


def findings(text):
    for line in text[:64000].splitlines():
        counts = re.findall(r"\b(\d{1,6}) (passed|failed|skipped|errors?)\b", line, re.I)
        if counts:
            yield "Test output: " + ", ".join(f"{n} {label}" for n, label in counts[:5])
        exception = re.match(r"^\s*(?:E\s+|(?:FAILED|ERROR) .+? - )?(\w+Error)(?::|$)", line)
        if exception and exception[1] in LABELS:
            yield "Observed " + exception[1] + "."
            continue
        for pattern, hint in HINTS:
            if re.search(pattern, line, re.I):
                yield hint
