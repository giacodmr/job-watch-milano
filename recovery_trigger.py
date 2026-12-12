"""Offline prototype of the external morning check. No network transport."""
from dataclasses import dataclass
from datetime import datetime, time
from threading import Lock

from collection_freshness import ROME, collection_plan, recovery_needed, workday
from pipeline_state import load


@dataclass(frozen=True)
class Observation:
    day: str
    local_time: time
    due: str
    runner: str
    receipt: str


def observe(root, at, runner, receipt):
    """Read one coherent published checkout and an injected Actions status."""
    day = str(workday(at))
    clock = datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(ROME).time()
    history = load("pipeline_execution.json", {}, root).get("collection_attempts", {})
    if history.get("workday") != day:
        history = {}
    plan = collection_plan(root, at)
    if not plan:
        due = "inconsistent" if recovery_needed(root, at) else "idle"
    elif any(scope is None and not history.get(batch, {}).get("full")
             for batch, scope in plan.items()):
        due = "initial"
    else:
        due = "retry"
    return Observation(day, clock, due, runner, receipt)


def decide(state):
    """One external intervention per workday, including an uncertain send."""
    if state.runner == "published":
        return "published"
    if state.runner in {"queued", "in_progress"}:
        return state.runner
    if state.runner != "idle":
        return "unknown_runner"
    if state.receipt != "none":
        return "reconcile" if state.receipt == "unknown" else state.receipt
    if not time(8) <= state.local_time < time(8, 15):
        return "outside_window"
    if state.due in {"initial", "retry"}:
        return "request"
    return state.due


class SimulatedDispatch:
    """In-memory stand-in for a unique reservation and GitHub dispatch receipt."""
    def __init__(self):
        self.lock = Lock()
        self.receipts = {}
        self.calls = []

    def check(self, root, at, runner="idle", *, lose_reply=False):
        key = f"collect:{workday(at)}:morning"
        with self.lock:
            state = observe(root, at, runner, self.receipts.get(key, "none"))
            action = decide(state)
            if runner in {"queued", "in_progress", "published"} and key in self.receipts:
                self.receipts[key] = runner
            if action != "request":
                return action
            self.receipts[key] = "unknown"
            self.calls.append({"ref": "main", "inputs": {
                "stage": "collect", "mode": "recovery", "recovery_day": state.day,
            }})
            if not lose_reply:
                self.receipts[key] = "accepted"
            return self.receipts[key]
