"""The narration stage's runner: dependency levels bottom-up, cached items reused, the rest called in
parallel, each result appended to the JSONL as it lands."""

import json
import logging
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from functools import reduce
from pathlib import Path
from typing import TypedDict

from org.mojo.tools.flow_explain.completers import Completer
from org.mojo.tools.flow_explain.prompts import (
    PROMPT_VERSIONS,
    SYSTEM,
    expected_for,
    parse_output,
    user_prompt,
)
from org.mojo.tools.flow_explain.requests import NarrationRequest, input_hash, levels

log = logging.getLogger("flow-narrate")
PROGRESS_INTERVAL_SECONDS = 5.0
ATTEMPTS = 2


class NarrationRecord(TypedDict):
    key: str
    kind: str
    inputHash: str
    promptVersion: int
    model: str
    output: dict[str, object]


@dataclass(frozen=True)
class RunReport:
    called: int
    reused: int
    failed: list[tuple[str, str]]
    input_tokens: int
    output_tokens: int
    outputs: dict[str, dict[str, object]] = field(default_factory=dict)


@dataclass(frozen=True)
class Outcome:
    request: NarrationRequest
    hash: str
    output: dict[str, object]
    error: str
    input_tokens: int
    output_tokens: int


def load_records(path: Path) -> dict[str, NarrationRecord]:
    """The latest record per key; a missing file is an empty narration."""
    if not path.exists():
        return {}
    records = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return {r["key"]: r for r in records}


def write_records(path: Path, records: dict[str, NarrationRecord]) -> None:
    """Rewrites the file with one record per key, sorted, replacing it atomically."""
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(
        "".join(
            json.dumps(records[k], ensure_ascii=False, sort_keys=True) + "\n"
            for k in sorted(records)
        ),
        encoding="utf-8",
    )
    temp.replace(path)


def appender(path: Path) -> Callable[[NarrationRecord], None]:
    def append(record: NarrationRecord) -> None:
        with path.open("a", encoding="utf-8") as out:
            out.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")

    return append


def _call(
    completer: Completer, request: NarrationRequest, hash_: str, prompt: str
) -> Outcome:
    expected = expected_for(request)
    tokens_in = tokens_out = 0
    error = ""
    for _ in range(ATTEMPTS):
        try:
            reply = completer.complete(SYSTEM, prompt, expected)
        except (
            Exception
        ) as e:  # a backend failure is recorded against this item, not fatal to the run
            error = f"{type(e).__name__}: {e}"
            continue
        tokens_in += reply.input_tokens
        tokens_out += reply.output_tokens
        try:
            return Outcome(
                request,
                hash_,
                parse_output(request.kind, reply.text, expected),
                "",
                tokens_in,
                tokens_out,
            )
        except ValueError as e:
            error = f"invalid reply: {e}"
    return Outcome(request, hash_, {}, error, tokens_in, tokens_out)


class _Progress:
    def __init__(self, total: int, clock: Callable[[], float]):
        self.total, self.clock = total, clock
        self.started = self.last = clock()
        self.done = self.failed = self.tokens = 0

    def tick(self, failed: bool, tokens: int) -> None:
        self.done += 1
        self.failed += failed
        self.tokens += tokens
        now = self.clock()
        if now - self.last >= PROGRESS_INTERVAL_SECONDS or self.done == self.total:
            self.last = now
            elapsed = now - self.started
            remaining = elapsed / self.done * (self.total - self.done)
            log.info(
                "%d/%d · %d failed · %.1fs elapsed · ~%.0fs left · %.1fk tokens",
                self.done,
                self.total,
                self.failed,
                elapsed,
                remaining,
                self.tokens / 1000,
            )


def run(
    requests: list[NarrationRequest],
    completer: Completer,
    model: str,
    existing: dict[str, NarrationRecord],
    append: Callable[[NarrationRecord], None],
    concurrency: int,
    clock: Callable[[], float] = time.monotonic,
) -> RunReport:
    ordered = levels(requests)
    outputs: dict[str, dict[str, object]] = {}
    reused = 0
    failed: list[tuple[str, str]] = []
    tokens_in = tokens_out = 0
    called = 0
    started = clock()
    for index, level in enumerate(ordered, start=1):
        hashes = {
            r.key: input_hash(
                r,
                PROMPT_VERSIONS[r.kind],
                model,
                {d: outputs.get(d, {}) for d in r.depends_on},
            )
            for r in level
        }
        cached = [
            r
            for r in level
            if existing.get(r.key, {}).get("inputHash") == hashes[r.key]
        ]
        todo = [r for r in level if r not in cached]
        outputs.update({r.key: existing[r.key]["output"] for r in cached})
        reused += len(cached)
        log.info(
            "level %d/%d · %d requests · %d cached · %d to call",
            index,
            len(ordered),
            len(level),
            len(cached),
            len(todo),
        )
        if not todo:
            continue
        progress = _Progress(len(todo), clock)
        with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
            futures = [
                pool.submit(_call, completer, r, hashes[r.key], user_prompt(r, outputs))
                for r in todo
            ]
            for future in as_completed(futures):
                outcome = future.result()
                called += 1
                tokens_in += outcome.input_tokens
                tokens_out += outcome.output_tokens
                if outcome.error:
                    failed.append((outcome.request.key, outcome.error))
                    log.warning("FAILED %s: %s", outcome.request.key, outcome.error)
                else:
                    outputs[outcome.request.key] = outcome.output
                    append(
                        {
                            "key": outcome.request.key,
                            "kind": outcome.request.kind.value,
                            "inputHash": outcome.hash,
                            "promptVersion": PROMPT_VERSIONS[outcome.request.kind],
                            "model": model,
                            "output": outcome.output,
                        }
                    )
                progress.tick(
                    bool(outcome.error), outcome.input_tokens + outcome.output_tokens
                )
    log.info(
        "done · %d called · %d reused · %d failed · %d input tokens · %d output tokens · %.1fs",
        called,
        reused,
        len(failed),
        tokens_in,
        tokens_out,
        clock() - started,
    )
    return RunReport(called, reused, failed, tokens_in, tokens_out, outputs)


@dataclass(frozen=True)
class Plan:
    new: int
    cached: int
    stale: int


def plan(
    requests: list[NarrationRequest], model: str, existing: dict[str, NarrationRecord]
) -> dict[str, Plan]:
    """Per kind: how many items a run would call fresh, reuse, or refresh. A parent whose dependency
    will be regenerated counts as stale (or new), since its inputs are about to change.
    """
    outputs = {k: r["output"] for k, r in existing.items()}

    def classify(status: dict[str, str], r: NarrationRequest) -> str:
        record = existing.get(r.key)
        if not record:
            return "new"
        changing = any(status.get(d) != "cached" for d in r.depends_on)
        current = record["inputHash"] == input_hash(
            r,
            PROMPT_VERSIONS[r.kind],
            model,
            {d: outputs.get(d, {}) for d in r.depends_on},
        )
        return "cached" if current and not changing else "stale"

    status = reduce(
        lambda done, level: {**done, **{r.key: classify(done, r) for r in level}},
        levels(requests),
        {},
    )
    kinds = dict.fromkeys(r.kind.value for r in requests)

    def count(kind: str, state: str) -> int:
        return sum(
            1 for r in requests if r.kind.value == kind and status[r.key] == state
        )

    return {
        k: Plan(count(k, "new"), count(k, "cached"), count(k, "stale")) for k in kinds
    }
