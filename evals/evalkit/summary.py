"""Percentiles and the results table (pure functions, no I/O).

Conventions:
- Last record wins per attempt key BEFORE summarising (a resumed run may
  contain several records for one attempt; only the last counts).
- graded = pass + wrong. success% = pass / graded. The other outcomes
  (transient_error, request_error, judge_error, judge_conflict,
  harness_error) are shown in their own columns, never as failures.
- p50/p95 latency are nearest-rank percentiles over GRADED attempts only
  (transient errors are retried, so their latency would skew the numbers).
- Tokens are summed over all (deduped) attempts; records without token
  data contribute 0.
- Cost: the known sum, with a "+?" suffix when any record had unknown
  cost or any call in the record had no cost. "-" with no data.
- "-" when there is no data (graded 0 -> "-" for success/p50/p95).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

__all__ = [
    "percentile_nearest_rank",
    "format_cost",
    "SummaryRow",
    "build_rows",
    "render_table",
]

GRADED_OUTCOMES = ("pass", "wrong")
OTHER_ERROR_OUTCOMES = (
    "request_error",
    "judge_error",
    "judge_conflict",
    "harness_error",
)
CATEGORY_ORDER = ("execution", "planning")

_TABLE_HEADERS = (
    "model",
    "category",
    "pass/graded",
    "success%",
    "invalid",
    "transient",
    "other",
    "p50s",
    "p95s",
    "tok_in",
    "tok_out",
    "cost",
)


def percentile_nearest_rank(values: list[float], p: int) -> float | None:
    """Nearest-rank percentile: sort ascending, take rank ceil(p/100 * n)
    (1-based). Documented per spec: no interpolation.

    p=50 is the median of the nearest-rank kind; p=95 of a small sample is
    usually the maximum. Returns None for an empty list.
    """
    if not values:
        return None
    ordered = sorted(values)
    rank = math.ceil(p / 100 * len(ordered))
    rank = max(1, min(rank, len(ordered)))
    return float(ordered[rank - 1])


def format_cost(known_sum: float | None, unknown: bool) -> str:
    """Format a cost cell: "1.234", "1.234+?" when some cost was unknown,
    or "-" with no data (known_sum is None, or non-finite)."""
    if known_sum is None:
        return "-"
    try:
        value = float(known_sum)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return "-"
    if not math.isfinite(value):
        return "-"
    text = f"{value:.3f}"
    if unknown:
        text += "+?"
    return text


@dataclass
class SummaryRow:
    """One model x category row (or the per-model total, category="all")."""

    model: str
    category: str
    passes: int = 0
    graded: int = 0
    invalid_tool_calls: int = 0
    transient: int = 0
    other_errors: int = 0
    latencies: list[float] = None  # type: ignore[assignment]
    tokens_in: int = 0
    tokens_out: int = 0
    cost_known_sum: float | None = None
    cost_unknown: bool = False

    def __post_init__(self):
        if self.latencies is None:
            self.latencies = []

    @property
    def p50(self) -> float | None:
        return percentile_nearest_rank(self.latencies, 50)

    @property
    def p95(self) -> float | None:
        return percentile_nearest_rank(self.latencies, 95)

    def add(self, record: dict) -> None:
        outcome = record.get("outcome")
        latency = record.get("latency_s")
        if outcome in GRADED_OUTCOMES:
            self.graded += 1
            if outcome == "pass":
                self.passes += 1
            if isinstance(latency, (int, float)) and not isinstance(latency, bool):
                latency_value = float(latency)
                if math.isfinite(latency_value):
                    self.latencies.append(latency_value)
        elif outcome == "transient_error":
            self.transient += 1
        elif outcome in OTHER_ERROR_OUTCOMES:
            self.other_errors += 1
        # Malformed numeric fields (e.g. in a hand-edited or corrupted
        # resumed record) count as 0/unknown instead of crashing the
        # summary; same guard style as the cost_unknown_calls block below.
        try:
            invalid = record.get("invalid_tool_calls") or 0
            self.invalid_tool_calls += int(invalid)
        except (TypeError, ValueError, OverflowError):
            pass
        tokens = record.get("tokens") or {}
        if isinstance(tokens, dict):
            try:
                self.tokens_in += int(tokens.get("prompt") or 0)
                self.tokens_out += int(tokens.get("completion") or 0)
            except (TypeError, ValueError, OverflowError):
                pass
        cost = record.get("cost")
        if cost is None:
            self.cost_unknown = True
        else:
            try:
                cost_value = float(cost)  # type: ignore[arg-type]
            except (TypeError, ValueError, OverflowError):
                self.cost_unknown = True
            else:
                if not math.isfinite(cost_value):
                    self.cost_unknown = True
                else:
                    if self.cost_known_sum is None:
                        self.cost_known_sum = 0.0
                    self.cost_known_sum += cost_value
        # "+?" also appears when another call in the same record had
        # no cost, even though the record's total cost is known.
        try:
            if int(record.get("cost_unknown_calls") or 0) > 0:
                self.cost_unknown = True
        except (TypeError, ValueError, OverflowError):
            pass


def _deduped(records: list[dict]) -> list[dict]:
    """Last record wins per key (file order). Records without a key are
    kept as-is (they cannot be deduped)."""
    # Imported lazily to keep this module free of store imports at load
    # time; the logic is the same one-liner as store.last_record_wins.
    order: list[str] = []
    by_key: dict[str, dict] = {}
    passthrough: list[dict] = []
    for record in records:
        key = record.get("key")
        if not key:
            passthrough.append(record)
            continue
        if key not in by_key:
            order.append(str(key))
        by_key[str(key)] = record
    return [by_key[k] for k in order] + passthrough


def build_rows(records: list[dict]) -> list[SummaryRow]:
    """Aggregate deduped records into per-(model, category) rows plus a
    per-model total row ("all"). Sorted by (model, category) with
    execution before planning; the total row follows its model's rows."""
    rows: dict[tuple[str, str], SummaryRow] = {}
    for record in _deduped(records):
        model = str(record.get("model") or "?")
        category = str(record.get("category") or "?")
        for key in ((model, category), (model, "all")):
            row = rows.get(key)
            if row is None:
                row = SummaryRow(model=model, category=key[1])
                rows[key] = row
            row.add(record)

    def sort_key(item):
        (model, category), _row = item
        cat_rank = CATEGORY_ORDER.index(category) if category in CATEGORY_ORDER else 99
        if category == "all":
            cat_rank = 100
        return (model, cat_rank, category)

    return [row for _key, row in sorted(rows.items(), key=sort_key)]


def _num_or_dash(value: float | None, digits: int = 2) -> str:
    if value is None:
        return "-"
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return "-"
    if not math.isfinite(number):
        return "-"
    return f"{number:.{digits}f}"


def _cells(row: SummaryRow) -> list[str]:
    if row.graded:
        success = f"{100.0 * row.passes / row.graded:.1f}"
    else:
        success = "-"
    return [
        row.model,
        row.category,
        f"{row.passes}/{row.graded}",
        success,
        str(row.invalid_tool_calls),
        str(row.transient),
        str(row.other_errors),
        _num_or_dash(row.p50),
        _num_or_dash(row.p95),
        str(row.tokens_in),
        str(row.tokens_out),
        format_cost(row.cost_known_sum, row.cost_unknown),
    ]


def _render_matrix(records: list[dict]) -> list[str]:
    """Compact task x model matrix of passes/graded. Columns are models
    (sorted), rows are tasks (sorted); a missing cell is "-"."""
    deduped = _deduped(records)
    models = sorted({str(r.get("model") or "?") for r in deduped})
    tasks = sorted({str(r.get("task") or "?") for r in deduped})
    if not models or not tasks:
        return []
    cell: dict[tuple[str, str], tuple[int, int]] = {}
    for record in deduped:
        task = str(record.get("task") or "?")
        model = str(record.get("model") or "?")
        passes, graded = cell.get((task, model), (0, 0))
        outcome = record.get("outcome")
        if outcome in GRADED_OUTCOMES:
            graded += 1
            if outcome == "pass":
                passes += 1
        cell[(task, model)] = (passes, graded)

    header = ["task"] + models
    body: list[list[str]] = []
    for task in tasks:
        row = [task]
        for model in models:
            passes, graded = cell.get((task, model), (0, 0))
            row.append(f"{passes}/{graded}" if graded else "-")
        body.append(row)
    widths = [
        max(len(header[i]), *(len(r[i]) for r in body)) for i in range(len(header))
    ]

    def line(cells: list[str]) -> str:
        return "  ".join(cells[i].ljust(widths[i]) for i in range(len(cells))).rstrip()

    lines = ["", "passes/graded by task:", line(header)]
    lines.extend(line(r) for r in body)
    return lines


def _judge_totals(records: list[dict]) -> tuple[int, int, int, float | None, bool]:
    """Sum judge calls/tokens/cost over deduped records (judge dicts).

    Judge usage is reported on its own line; it is not part of the
    cost of the model under test.
    """
    calls = 0
    tokens_in = 0
    tokens_out = 0
    cost_sum: float | None = None
    cost_unknown = False
    for record in _deduped(records):
        judge = record.get("judge")
        if not isinstance(judge, dict):
            continue
        try:
            calls += int(judge.get("calls") or 0)
        except (TypeError, ValueError, OverflowError):
            pass
        tokens = judge.get("tokens") or {}
        if isinstance(tokens, dict):
            try:
                tokens_in += int(tokens.get("prompt") or 0)
                tokens_out += int(tokens.get("completion") or 0)
            except (TypeError, ValueError, OverflowError):
                pass
        cost = judge.get("cost")
        if cost is None:
            if judge.get("calls"):
                cost_unknown = True
        else:
            try:
                cost_value = float(cost)  # type: ignore[arg-type]
            except (TypeError, ValueError, OverflowError):
                # Malformed judge cost counts as unknown, not a crash.
                if judge.get("calls"):
                    cost_unknown = True
            else:
                if not math.isfinite(cost_value):
                    if judge.get("calls"):
                        cost_unknown = True
                else:
                    if cost_sum is None:
                        cost_sum = 0.0
                    cost_sum += cost_value
        if judge.get("cost_unknown"):
            cost_unknown = True
    return calls, tokens_in, tokens_out, cost_sum, cost_unknown


def render_table(records: list[dict], judge_name: str | None = None) -> str:
    """Render the full ASCII summary table for ``records``.

    Layout: header, one row per (model, category) plus a total row per
    model, a blank line, and the task x model matrix. When there are no
    records, returns just the header and "(no data)". When a judge is
    configured (``judge_name`` given), a separate judge line sums the
    judge calls/tokens/cost from the records. When the run has no
    judge, a final line says the plans were scored on checks only.
    """
    rows = build_rows(records)
    cells = [_cells(row) for row in rows]
    all_lines = [list(_TABLE_HEADERS)] + cells
    widths = [
        max(len(line[i]) for line in all_lines) for i in range(len(_TABLE_HEADERS))
    ]

    def line(cs: list[str]) -> str:
        return "  ".join(cs[i].ljust(widths[i]) for i in range(len(cs))).rstrip()

    out_lines = [line(h) for h in all_lines[:1]]
    out_lines.extend(line(c) for c in cells)
    if not records:
        out_lines.append("(no data)")
        return "\n".join(out_lines)

    out_lines.extend(_render_matrix(records))

    if judge_name:
        calls, tokens_in, tokens_out, cost_sum, cost_unknown = _judge_totals(records)
        out_lines.append("")
        out_lines.append(
            f"judge {judge_name}: {calls} calls, tokens {tokens_in}/{tokens_out}, "
            f"cost {format_cost(cost_sum, cost_unknown)}"
        )
    else:
        plan_records = [r for r in _deduped(records) if r.get("kind") == "plan"]
        if plan_records and all(r.get("rubric") is None for r in plan_records):
            out_lines.append("")
            out_lines.append("plans: checks only (no rubric scores)")
    return "\n".join(out_lines)
