"""Process-local Gemini metrics and request limits, separate from simulation state."""
import os
from collections import Counter, defaultdict, deque
from contextlib import contextmanager
from contextvars import ContextVar
from time import monotonic, sleep


class UsageLimitError(RuntimeError):
    """A local limit prevented an HTTP attempt."""


class GeminiUsage:
    def __init__(self):
        self.session = defaultdict(Counter)
        self.steps = defaultdict(lambda: defaultdict(Counter))
        self._minute = defaultdict(deque)
        self._step = ContextVar("gemini_usage_step", default=None)

    @contextmanager
    def step(self, simulation, number):
        token = self._step.set((simulation, number))
        try:
            yield
        finally:
            self._step.reset(token)

    def record(self, operation, model, **metrics):
        key = (operation, model)
        self.session[key].update(metrics)
        step = self._step.get()
        if step is not None:
            self.steps[step][key].update(metrics)

    def reserve(self, operation, model, *, retry):
        prefix = f"GEMINI_{operation.upper()}_"
        step = self._step.get()
        session_attempts = sum(row["attempts"] for (kind, _), row in self.session.items()
                               if kind == operation)
        step_attempts = 0 if step is None else sum(
            row["attempts"] for (kind, _), row in self.steps[step].items()
            if kind == operation
        )
        for suffix, count in (("SESSION_REQUESTS", session_attempts),
                              ("STEP_REQUESTS", step_attempts)):
            limit = self._limit(prefix + suffix)
            if suffix == "STEP_REQUESTS" and step is None:
                continue
            if limit is not None and count >= limit:
                self._block(operation, model, prefix + suffix, count, limit)

        rpm = self._limit(prefix + "RPM")
        if rpm == 0:
            self._block(operation, model, prefix + "RPM", 0, rpm)
        minute = self._minute[(operation, model)]
        while True:
            now = monotonic()
            while minute and now - minute[0] >= 60:
                minute.popleft()
            if rpm is None or len(minute) < rpm:
                break
            delay = 60 - (now - minute[0])
            self.record(operation, model, rpm_waits=1, rpm_wait_seconds=delay)
            print(f"Gemini {operation} {model} waiting {delay:.1f}s for a local RPM slot.")
            sleep(delay)
        minute.append(now)
        self.record(operation, model, attempts=1, retries=int(retry))

    @staticmethod
    def _limit(name):
        raw = os.environ.get(name)
        if raw is None:
            return None
        try:
            limit = int(raw)
            if limit >= 0:
                return limit
        except ValueError:
            pass
        raise UsageLimitError(f"{name} must be a nonnegative integer.")

    def _block(self, operation, model, name, count, limit):
        self.record(operation, model, blocked=1)
        raise UsageLimitError(
            f"Gemini {operation} blocked before HTTP dispatch by {name} ({count}/{limit})."
        )

    def record_tokens(self, operation, model, data):
        metadata = data.get("usageMetadata") if isinstance(data, dict) else None
        if not isinstance(metadata, dict):
            return
        fields = {
            "promptTokenCount": "input_tokens",
            "candidatesTokenCount": "output_tokens",
            "thoughtsTokenCount": "thought_tokens",
            "totalTokenCount": "total_tokens",
        }
        counts = {metric: metadata[field] for field, metric in fields.items()
                  if type(metadata.get(field)) is int and metadata[field] >= 0}
        if counts:
            self.record(operation, model, token_reports=1, **counts)

    def summary(self, step=None):
        rows = self.session if step is None else self.steps.get(step, {})
        label = "Gemini session usage" if step is None else f"Gemini usage for {step[0]} step {step[1]}"
        lines = [label]
        for (operation, model), row in sorted(rows.items()):
            attempts = row["attempts"]
            mean_ms = 1000 * row["latency_seconds"] / attempts if attempts else 0
            reported = [
                f"{row[metric]} {label}"
                for metric, label in (
                    ("input_tokens", "input"), ("output_tokens", "output"),
                    ("thought_tokens", "thinking"), ("total_tokens", "reported total"),
                )
                if metric in row
            ]
            tokens = ", ".join(reported) or "not reported"
            lines.append(
                f'  {operation} {model} | {attempts} attempts, {row["successes"]} OK, '
                f'{row["failures"]} failed, {row["retries"]} retries, {row["blocked"]} blocked '
                f'| cache {row["cache_hits"]} hit / {row["cache_misses"]} miss '
                f'| RPM waits {row["rpm_waits"]} ({row["rpm_wait_seconds"]:.1f}s scheduled) '
                f'| mean HTTP {mean_ms:.1f} ms | tokens {tokens}'
            )
        if not rows:
            lines.append("  No Gemini activity.")
        return "\n".join(lines)


usage = GeminiUsage()
