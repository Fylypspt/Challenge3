from collections import Counter
from datetime import datetime, timezone

started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
accepted = 0
skipped = 0
# Why messages were skipped, per field or reason. One message can have more than one problem.
problems: Counter[str] = Counter()


def message_accepted() -> None:
    global accepted
    accepted += 1


def message_skipped(reasons: list[str]) -> None:
    global skipped
    skipped += 1
    problems.update(set(reasons))


def summary() -> dict:
    total = accepted + skipped
    return {
        "since": started_at,
        "accepted": accepted,
        "skipped": skipped,
        "skipped_pct": round(skipped / total * 100, 2) if total else 0.0,
        "problems": dict(problems.most_common()),
    }
