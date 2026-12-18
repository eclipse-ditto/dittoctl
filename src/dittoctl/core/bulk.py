# Copyright (c) 2026 Contributors to the Eclipse Foundation
#
# See the NOTICE file(s) distributed with this work for additional
# information regarding copyright ownership.
#
# This program and the accompanying materials are made available under the
# terms of the Eclipse Public License 2.0 which is available at
# http://www.eclipse.org/legal/epl-2.0
#
# AI Disclosure: This file was largely AI-generated. The AI-generated
# portions are made available under CC0-1.0 and not subject to the
# project's licence. The human contributor has reviewed and verified
# that the code is correct.
#
# SPDX-License-Identifier: EPL-2.0 AND CC0-1.0
# Assisted-by: Anthropic Claude Opus 5.5 (claude-opus-5-5)
"""The bulk engine: run one operation per thing, concurrently, rate-limited, journaled and resumable."""

from __future__ import annotations

import json
import threading
import time
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, TextIO

from dittoctl.errors import DittoctlError, DittoError


class Category(StrEnum):
    OK = "ok"
    # Ditto skipped the write because the value didn't change (If-Equal: skip), or nothing needed to change
    UNCHANGED = "unchanged"
    # the request's --condition didn't match
    CONDITION_NOT_MET = "condition-not-met"
    # create-only (If-None-Match: *) on a thing that already exists
    EXISTS = "exists"
    # If-Match didn't match, also after re-reading (concurrent modification)
    CONFLICT = "conflict"
    NOT_FOUND = "not-found"
    FAILED = "failed"
    # dry run: what would be sent
    PLANNED = "planned"


FAILURES = frozenset({Category.CONFLICT, Category.NOT_FOUND, Category.FAILED})


@dataclass
class Outcome:
    thing_id: str
    category: Category
    status: int | None = None
    error: str | None = None
    message: str | None = None
    # dry run: the planned request; messages: the response
    detail: Any = None
    # Ditto's explanation of an error, e.g. which fields don't conform to the thing's WoT model
    description: str | None = None
    # per JSON pointer, why the payload didn't conform to the WoT model (wot:payload.validation.error)
    validation_details: dict[str, list[str]] | None = None

    @property
    def failed(self) -> bool:
        return self.category in FAILURES


def is_unchanged(exc: DittoError) -> bool:
    """Ditto answers If-Equal: skip with 412 like a failed If-Match; only the message tells them apart."""
    return exc.status == 412 and "previous value was equal" in (exc.message or "")


def classify(thing_id: str, exc: Exception) -> Outcome:
    """Map an error of one thing's operation to an outcome."""
    if isinstance(exc, DittoError):
        if exc.status == 412:
            if exc.condition_failed:
                category = Category.CONDITION_NOT_MET
            elif is_unchanged(exc):
                category = Category.UNCHANGED
            else:
                category = Category.CONFLICT
        else:
            category = Category.NOT_FOUND if exc.status == 404 else Category.FAILED
        return Outcome(
            thing_id,
            category,
            exc.status,
            exc.error,
            exc.message,
            description=exc.description,
            validation_details=exc.validation_details,
        )
    if isinstance(exc, DittoctlError):
        return Outcome(thing_id, Category.FAILED, None, "dittoctl", str(exc))
    return Outcome(thing_id, Category.FAILED, None, type(exc).__name__, str(exc))


class RateLimiter:
    """Spaces calls evenly to at most ``rate`` per second, across threads."""

    def __init__(
        self, rate: float, clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep
    ) -> None:
        if rate <= 0:
            raise DittoctlError("--rate must be greater than 0")
        self.interval = 1.0 / rate
        self.clock = clock
        self.sleep = sleep
        self._next = 0.0
        self._lock = threading.Lock()

    def acquire(self) -> None:
        with self._lock:
            now = self.clock()
            slot = max(now, self._next)
            self._next = slot + self.interval
        if slot > now:
            self.sleep(slot - now)


class Journal:
    """Append-only record of finished things (``id<TAB>category``) so that an interrupted run can be resumed.

    Failed things are not recorded: a resumed run tries them again.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()
        self._file: TextIO | None = None

    def completed(self) -> set[str]:
        if not self.path.exists():
            return set()
        with self.path.open(encoding="utf-8") as f:
            return {line.split("\t", 1)[0] for line in f if line.strip() and not line.startswith("#")}

    def record(self, outcome: Outcome) -> None:
        if outcome.failed or outcome.category == Category.PLANNED:
            return
        with self._lock:
            if self._file is None:
                self._file = self.path.open("a", encoding="utf-8")
            self._file.write(f"{outcome.thing_id}\t{outcome.category}\n")
            self._file.flush()

    def close(self) -> None:
        if self._file:
            self._file.close()


class FailureLog:
    """Writes failed things as ``id<TAB>status<TAB>error<TAB>message<TAB>description<TAB>validationDetails``.

    The validation details are compact JSON. The file can be used as ``--ids-file``.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()
        self._file: TextIO | None = None

    def record(self, outcome: Outcome) -> None:
        if not outcome.failed:
            return
        message, description = (
            (text or "").replace("\t", " ").replace("\n", " ") for text in (outcome.message, outcome.description)
        )
        details = (
            json.dumps(outcome.validation_details, ensure_ascii=False, separators=(",", ":"))
            if outcome.validation_details
            else ""
        )
        with self._lock:
            if self._file is None:
                self._file = self.path.open("w", encoding="utf-8")
                self._file.write("# thingId\tstatus\terror\tmessage\tdescription\tvalidationDetails\n")
            self._file.write(
                f"{outcome.thing_id}\t{outcome.status or ''}\t{outcome.error or ''}\t{message}\t{description}"
                f"\t{details}\n"
            )
            self._file.flush()

    def close(self) -> None:
        if self._file:
            self._file.close()


SUMMARY_BY = ("error", "path")


@dataclass(frozen=True)
class FailureGroup:
    status: int | None
    error: str | None
    # with summary by "path": the JSON pointer and reason of a WoT validation error
    path: str | None = None
    reason: str | None = None


class FailureSummary:
    """Counts failures per Ditto error, or (``by="path"``) per error, WoT validation path and reason.

    A thing with several validation errors counts once per path and reason.
    """

    def __init__(self, by: str) -> None:
        if by not in SUMMARY_BY:
            raise DittoctlError(f"unknown summary '{by}', expected one of {', '.join(SUMMARY_BY)}")
        self.by = by
        self._counts: Counter[FailureGroup] = Counter()
        self._examples: dict[FailureGroup, str] = {}

    def add(self, outcome: Outcome) -> None:
        if not outcome.failed:
            return
        for group in self._groups(outcome):
            self._counts[group] += 1
            self._examples.setdefault(group, outcome.thing_id)

    def _groups(self, outcome: Outcome) -> list[FailureGroup]:
        if self.by == "path" and outcome.validation_details:
            return [
                FailureGroup(outcome.status, outcome.error, path, reason.removeprefix(": "))
                for path, reasons in outcome.validation_details.items()
                for reason in reasons
            ]
        return [FailureGroup(outcome.status, outcome.error)]

    def rows(self) -> list[dict[str, Any]]:
        """The groups, most frequent first, each with its count and the id of one thing it occurred for."""
        ordered = sorted(self._counts.items(), key=lambda kv: (-kv[1], str(kv[0].error), str(kv[0].path)))
        rows = []
        for group, count in ordered:
            row: dict[str, Any] = {"count": count, "status": group.status, "error": group.error}
            if self.by == "path":
                row["path"] = group.path
                row["reason"] = group.reason
            row["example"] = self._examples[group]
            rows.append(row)
        return rows


@dataclass
class Summary:
    total: int
    counts: Counter[Category] = field(default_factory=Counter)
    skipped_by_journal: int = 0
    elapsed: float = 0.0
    interrupted: bool = False
    # stopped early because --max-failures was reached
    stopped: bool = False

    @property
    def processed(self) -> int:
        return sum(self.counts.values())

    @property
    def failures(self) -> int:
        return sum(n for category, n in self.counts.items() if category in FAILURES)

    def describe(self, noun: str = "things") -> str:
        parts = [f"{category} {n}" for category, n in sorted(self.counts.items(), key=lambda kv: -kv[1])]
        if self.skipped_by_journal:
            parts.append(f"already done (journal) {self.skipped_by_journal}")
        rate = f" ({self.processed / self.elapsed:.0f}/s)" if self.elapsed > 0 and self.processed else ""
        return f"{self.processed} of {self.total} {noun} in {self.elapsed:.1f}s{rate}: " + (", ".join(parts) or "none")


def run_bulk(
    thing_ids: Sequence[str],
    operation: Callable[[str], Outcome],
    *,
    concurrency: int = 8,
    rate: float | None = None,
    journal: Journal | None = None,
    resume: bool = False,
    failure_log: FailureLog | None = None,
    on_outcome: Callable[[Outcome], None] | None = None,
    max_failures: int | None = None,
) -> Summary:
    """Run ``operation`` for each thing id with up to ``concurrency`` in flight.

    Errors raised by an operation are classified per thing and don't stop the run, unless ``max_failures`` are
    reached: then no new things are started (counted as soon as an operation fails, also with several things in
    flight), the ones already running finish, and the summary has ``stopped`` set.
    Ctrl+C likewise stops submitting new things, waits for the ones in flight and returns a summary with
    ``interrupted`` set. With a journal, both can be resumed.
    """
    if concurrency < 1:
        raise DittoctlError("--concurrency must be at least 1")
    if max_failures is not None and max_failures < 1:
        raise DittoctlError("--max-failures must be at least 1")
    done_before = journal.completed() if journal and resume else set()
    pending: Iterable[str] = [i for i in thing_ids if i not in done_before]
    summary = Summary(total=len(thing_ids), skipped_by_journal=len(thing_ids) - len(pending))
    limiter = RateLimiter(rate) if rate else None
    started = time.monotonic()

    # counted by the workers as soon as an outcome is known: a worker starts the next queued thing before the main
    # thread has seen the previous outcome, so the summary's count would let a few more things start
    failed_in_workers = 0
    failed_lock = threading.Lock()
    stop = threading.Event()

    def task(thing_id: str) -> Outcome | None:
        nonlocal failed_in_workers
        if stop.is_set():
            return None  # not started: --max-failures was reached
        if limiter:
            limiter.acquire()
        try:
            outcome = operation(thing_id)
        except Exception as e:
            outcome = classify(thing_id, e)
        if max_failures is not None and outcome.failed:
            with failed_lock:
                failed_in_workers += 1
                if failed_in_workers >= max_failures:
                    stop.set()
        return outcome

    def finish(future: Future[Outcome | None]) -> None:
        if future.cancelled():
            return
        outcome = future.result()
        if outcome is None:
            return
        summary.counts[outcome.category] += 1
        if journal:
            journal.record(outcome)
        if failure_log:
            failure_log.record(outcome)
        if on_outcome:
            on_outcome(outcome)

    def failures_reached() -> bool:
        return stop.is_set()

    executor = ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix="dittoctl-bulk")
    in_flight: set[Future[Outcome | None]] = set()
    try:
        for thing_id in pending:
            while len(in_flight) >= concurrency * 2:
                done, in_flight = wait(in_flight, return_when=FIRST_COMPLETED)
                for future in done:
                    finish(future)
            if failures_reached():
                break
            in_flight.add(executor.submit(task, thing_id))
        while in_flight:
            if failures_reached():
                for future in in_flight:
                    future.cancel()  # only the ones that haven't started yet
            done, in_flight = wait(in_flight, return_when=FIRST_COMPLETED)
            for future in done:
                finish(future)
    except KeyboardInterrupt:
        summary.interrupted = True
        for future in in_flight:
            future.cancel()
        for future in in_flight:
            if not future.cancelled():
                finish(future)
    finally:
        executor.shutdown(wait=True, cancel_futures=True)
        summary.elapsed = time.monotonic() - started
        summary.stopped = failures_reached() and summary.processed < len(pending)
        if journal:
            journal.close()
        if failure_log:
            failure_log.close()
    return summary
