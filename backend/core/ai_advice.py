"""AI sleep advice for conveyors, using Georgi's model in backend/ai.

The model only gives advice for the dashboard. It never sends a command to a machine:
a person still presses the sleep button, and the belt wakes up by itself when a product comes.
"""

from collections import deque
from datetime import datetime
from typing import Protocol

from core.config import AI_HISTORY_S
from core.models import StatusMessage
from core.reports import starts_in_last_hour

# Advice only makes sense while the belt is on. Asleep, offline or emergency stop: no advice.
ADVICE_STATES = {"active", "idle"}


class Predictor(Protocol):
    meta: dict

    def predict(self, *, seconds_since_product_s: float, products_per_min: float, avg_interval_s: float) -> dict: ...


predictor: Predictor | None = None
load_error: str | None = None

# machine_id -> times a new product reached the sensor, at most AI_HISTORY_S old
arrivals: dict[str, deque[datetime]] = {}
# machine_id -> whether the sensor saw a product in the last message
was_detected: dict[str, bool] = {}


def load_model() -> None:
    """Loading scikit-learn takes a few seconds on the Pi, so main.py runs this in a thread.
    When it fails the dashboard keeps working, only without advice."""
    global predictor, load_error
    try:
        from ai.ai_predictor import GreenFactoryPredictor

        predictor = GreenFactoryPredictor()
        load_error = None
        print("AI model loaded, sleep advice is on")
    except Exception as error:
        predictor = None
        load_error = f"{type(error).__name__}: {error}"
        print(f"The AI model could not be loaded, there is no sleep advice: {load_error}")


def remember_product(status: StatusMessage) -> None:
    """A product counts once, when the sensor goes from free to blocked (same rule as the reports)."""
    machine_id = status.machine_id
    is_new_product = status.is_product_detected and not was_detected.get(machine_id, False)
    was_detected[machine_id] = status.is_product_detected
    times = arrivals.setdefault(machine_id, deque())
    if is_new_product:
        times.append(status.ts)
    while times and (status.ts - times[0]).total_seconds() > AI_HISTORY_S:
        times.popleft()


def model_inputs(times: deque[datetime], now: datetime) -> dict[str, float] | None:
    """The 3 numbers the model was trained on. It needs at least 2 products for the average gap."""
    if len(times) < 2:
        return None
    ordered = list(times)
    gaps = [(later - earlier).total_seconds() for earlier, later in zip(ordered, ordered[1:])]
    return {
        "seconds_since_product_s": max(0.0, (now - ordered[-1]).total_seconds()),
        # This second and the 59 before it, like in the training data
        "products_per_min": float(sum(1 for ts in ordered if (now - ts).total_seconds() < 60)),
        "avg_interval_s": sum(gaps) / len(gaps),
    }


def horizon_s() -> int | None:
    """How many seconds ahead the model looks. It is set when the model is trained, not a setting."""
    horizon = predictor.meta.get("horizon_seconds") if predictor is not None else None
    return int(horizon) if isinstance(horizon, (int, float)) else None


def advice_for(status: StatusMessage, settings: dict[str, float]) -> dict | None:
    """None: no advice to show. Otherwise {"is_advised", "chance_pct", "horizon_s"}, where chance_pct is the
    chance that no product comes in the next horizon_s seconds, or None while there are not enough products yet."""
    if status.machine_type != "conveyor":
        return None
    remember_product(status)

    if not settings.get("ai_advice_on") or predictor is None:
        return None
    if status.state not in ADVICE_STATES or status.is_estop_pressed:
        return None

    inputs = model_inputs(arrivals[status.machine_id], status.ts)
    if inputs is None:
        return {"is_advised": False, "chance_pct": None, "horizon_s": horizon_s()}
    try:
        result = predictor.predict(**inputs)
    except Exception as error:
        print(f"{status.machine_id}: the AI model gave an error: {error}")
        return None
    if result.get("status") != "ok":
        return {"is_advised": False, "chance_pct": None, "horizon_s": horizon_s()}

    chance = float(result["probability_no_product_within_10s"])
    # A product on the sensor right now means the belt is busy, so no sleep advice then
    is_advised = not status.is_product_detected and chance * 100 >= settings["ai_min_confidence_pct"]
    # When the starts for this hour are used up the belt can't sleep, so advising it would only confuse.
    # Checked last, so the database is only asked in the few seconds the advice would show.
    if is_advised and starts_in_last_hour(status.machine_id) >= settings["max_starts_per_hour"]:
        is_advised = False
    return {"is_advised": is_advised, "chance_pct": round(chance * 100), "horizon_s": horizon_s()}
