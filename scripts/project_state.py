"""Local, opt-in research state registry. Never launches tasks or grants authority."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

REQUIRED = {"code", "protocol", "config", "data", "seed", "command"}
TERMINAL = {"completed", "failed", "cancelled"}
TRANSITIONS = {"reserved": {"running", "failed", "cancelled", "completed"},
               "running": TERMINAL}
MAX_EVIDENCE_BYTES = 16 * 1024 * 1024


class StateError(ValueError):
    pass


def now():
    return datetime.now(timezone.utc).isoformat()


def json_object(path):
    with Path(path).open(encoding="utf-8") as f:
        obj = json.load(f)
    if not isinstance(obj, dict):
        raise StateError("JSON must be an object")
    return obj


def digest(path):
    if path.stat().st_size > MAX_EVIDENCE_BYTES:
        raise StateError("Use a small result manifest or summary, not a large artifact")
    with path.open("rb") as f:
        data = f.read(MAX_EVIDENCE_BYTES + 1)
    if len(data) > MAX_EVIDENCE_BYTES:
        raise StateError("Evidence exceeds 16 MiB")
    return hashlib.sha256(data).hexdigest()


def fingerprint(spec):
    if REQUIRED - set(spec):
        raise StateError("Missing experiment fields: " + ", ".join(sorted(REQUIRED - set(spec))))
    if any(spec[k] is None or spec[k] == "" for k in REQUIRED):
        raise StateError("Experiment identity fields must not be empty")
    try:
        raw = json.dumps(spec, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                         allow_nan=False).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise StateError("Invalid spec: " + str(exc)) from exc
    return hashlib.sha256(raw).hexdigest()


class Registry:
    def __init__(self, project):
        self.root = Path(project).expanduser().resolve(strict=True)
        if not self.root.is_dir():
            raise StateError("Project is not a directory")
        self.directory = self.root / ".yanflow"
        self.path = self.directory / "state.json"
        self.lock = self.directory / "write.lock"
        self.guard()

    def guard(self):
        for path in (self.directory, self.path, self.lock):
            if path.is_symlink():
                raise StateError("Registry paths must not be symbolic links")

    def local_file(self, value):
        p = (self.root / value).resolve(strict=True)
        if not p.is_relative_to(self.root) or not p.is_file():
            raise StateError("Source or evidence must be a regular file inside the project")
        if p.is_relative_to(self.directory):
            raise StateError("Registry files cannot be their own evidence")
        return p

    def file_ref(self, value):
        p = self.local_file(value)
        return {"path": p.relative_to(self.root).as_posix(), "sha256": digest(p)}

    def verify_ref(self, ref):
        try:
            p = self.local_file(ref["path"])
            return "matches" if digest(p) == ref["sha256"] else "changed"
        except FileNotFoundError:
            return "missing"
        except (OSError, StateError):
            return "unverified"

    def read(self):
        self.guard()
        if not self.path.is_file():
            raise StateError("Not initialized; use existing project records or explicitly init")
        s = json_object(self.path)
        if s.get("schema_version") != 1 or not isinstance(s.get("runs"), dict):
            raise StateError("Unsupported or invalid registry")
        return s

    @contextmanager
    def writing(self, create=False):
        self.guard()
        if create:
            self.directory.mkdir(exist_ok=True)
        if not self.directory.is_dir():
            raise StateError("Not initialized")
        try:
            self.lock.mkdir()
        except FileExistsError as exc:
            raise StateError("Registry busy; check writer before retrying") from exc
        try:
            yield
        finally:
            self.lock.rmdir()

    def save(self, s):
        self.guard()
        # Temp file on the same filesystem for atomic replacement.
        fd, temp = tempfile.mkstemp(prefix=".state-", dir=self.directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                json.dump(s, handle, ensure_ascii=False, indent=2, allow_nan=False)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, self.path)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)

    def init(self, source, next_action):
        ref = self.file_ref(source)
        if not next_action.strip():
            raise StateError("Next action must not be empty")
        with self.writing(create=True):
            if self.path.exists():
                raise StateError("Already initialized; existing state left unchanged")
            s = {"schema_version": 1, "revision": 0, "source": ref,
                 "next_action": next_action, "decisions": [], "runs": {}}
            self.save(s)
        return s

    def status(self):
        s = self.read()
        source_status = self.verify_ref(s["source"])
        try:
            res = subprocess.run(["git", "-C", str(self.root), "rev-parse", "HEAD"],
                                 text=True, capture_output=True, timeout=5)
            head = res.stdout.strip() if res.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired):
            head = None
        result = {"state": s, "source_status": source_status, "current_git_head": head,
                  "next_requires_review": source_status != "matches",
                  "run_status_is_recorded_not_live": True, "evidence_status": {}}
        for run_id, run in s["runs"].items():
            result["evidence_status"][run_id] = [
                {**ref, "verification": self.verify_ref(ref)} for ref in run["evidence"]]
        return result

    def set_next(self, next_action, reason, revision):
        if not next_action.strip() or not reason.strip():
            raise StateError("Next action and reason required")
        with self.writing():
            s = self.read()
            if revision != s["revision"]:
                raise StateError("Revision changed; read latest state first")
            ref = self.file_ref(s["source"]["path"])
            s["decisions"].append({"at": now(), "previous": s["next_action"],
                                   "next": next_action, "reason": reason, "source": ref})
            s["source"], s["next_action"] = ref, next_action
            s["revision"] += 1
            self.save(s)
        return s

    def check(self, spec):
        ident = fingerprint(spec)
        s = self.read()
        matching = [{"id": key, "status": run["status"], "locator": run["locator"]}
                    for key, run in s["runs"].items() if run["fingerprint"] == ident]
        return {"fingerprint": ident, "matching": matching, "registered": bool(matching),
                "remote_processes_checked": False}

    def reserve(self, run_id, spec, retry_of=None, reason=None):
        ident = fingerprint(spec)
        if not run_id.strip():
            raise StateError("Run ID required")
        with self.writing():
            s = self.read()
            if run_id in s["runs"]:
                raise StateError("Run ID already registered")
            matches = {key: run for key, run in s["runs"].items() if run["fingerprint"] == ident}
            if any(r["status"] not in TERMINAL for r in matches.values()):
                raise StateError("Matching run is reserved or active; verify actual process")
            if matches:
                if retry_of not in matches or not reason or not reason.strip():
                    raise StateError("Matching run exists; intentional repeat requires --retry-of and --reason")
            elif retry_of:
                raise StateError("Retry must reference a matching experiment")
            run = {"fingerprint": ident, "spec": spec, "status": "reserved",
                   "locator": None, "evidence": [], "retry_of": retry_of,
                   "history": [{"status": "reserved", "at": now(), "reason": reason}]}
            s["runs"][run_id] = run
            s["revision"] += 1
            self.save(s)
        return run

    def record(self, run_id, status, locator=None, evidence=(), reason=None):
        refs = [self.file_ref(p) for p in evidence]
        with self.writing():
            s = self.read()
            run = s["runs"].get(run_id)
            if run is None:
                raise StateError("Unknown run ID")
            if status not in TRANSITIONS.get(run["status"], set()):
                raise StateError("Invalid transition; finished runs remain historical")
            if status == "running" and not (locator and locator.strip()):
                raise StateError("Running requires a real process/job locator")
            if status == "completed" and not refs:
                raise StateError("Completed requires a local result evidence file")
            if status in {"failed", "cancelled"} and not (reason and reason.strip()):
                raise StateError("Failed/cancelled requires a reason")
            run["status"] = status
            run["locator"] = locator or run["locator"]
            run["evidence"] = refs or run["evidence"]
            run["history"].append({"status": status, "at": now(), "locator": locator,
                                   "reason": reason, "evidence": refs})
            s["revision"] += 1
            self.save(s)
        return run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path)
    sub = parser.add_subparsers(dest="action", required=True)
    init = sub.add_parser("init")
    init.add_argument("--source", required=True)
    init.add_argument("--next", required=True)
    sub.add_parser("status")
    nxt = sub.add_parser("next")
    nxt.add_argument("--next", required=True)
    nxt.add_argument("--reason", required=True)
    nxt.add_argument("--revision", required=True, type=int)
    for command in ("check", "reserve"):
        p = sub.add_parser(command)
        p.add_argument("--spec", type=Path, required=True)
        if command == "reserve":
            p.add_argument("--id", required=True)
            p.add_argument("--retry-of")
            p.add_argument("--reason")
    rec = sub.add_parser("record")
    rec.add_argument("--id", required=True)
    rec.add_argument("--status", required=True, choices=["running", "completed", "failed", "cancelled"])
    rec.add_argument("--locator")
    rec.add_argument("--evidence", action="append", default=[])
    rec.add_argument("--reason")
    args = parser.parse_args()
    try:
        reg = Registry(args.project)
        if args.action == "init":
            output = reg.init(args.source, args.next)
        elif args.action == "status":
            output = reg.status()
        elif args.action == "next":
            output = reg.set_next(args.next, args.reason, args.revision)
        elif args.action == "check":
            output = reg.check(json_object(args.spec))
        elif args.action == "reserve":
            output = reg.reserve(args.id, json_object(args.spec), args.retry_of, args.reason)
        else:
            output = reg.record(args.id, args.status, args.locator, args.evidence, args.reason)
        print(json.dumps(output, ensure_ascii=False, indent=2))
    except (StateError, OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
