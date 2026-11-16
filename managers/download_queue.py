"""Pure queue-state helpers for download scheduling."""


def get_worker_queue_action(worker) -> str:
    """Return ``start``, ``keep`` or ``discard`` for a queued worker.

    Unknown pause reasons are treated as manual pauses so the scheduler never
    overrides a pause unless it knows the network manager owns it.
    """
    if bool(getattr(worker, "is_cancelled", False)):
        return "discard"

    # A QThread cannot be started again after it has finished. A thread that
    # was already started but finished during a network transition is stale.
    if bool(getattr(worker, "_manager_started", False)):
        try:
            if worker.isFinished():
                return "discard"
        except (AttributeError, RuntimeError, TypeError):
            pass

    if bool(getattr(worker, "is_paused", False)):
        if getattr(worker, "pause_reason", None) != "network":
            return "keep"

    return "start"


def take_next_startable_worker(waiting_workers):
    """Take the first eligible worker, preserving deferred items' relative order."""
    deferred = []
    discarded = []
    selected = None

    for _ in range(len(waiting_workers)):
        worker = waiting_workers.pop(0)
        action = get_worker_queue_action(worker)
        if action == "discard":
            discarded.append(worker)
        elif action == "keep":
            deferred.append(worker)
        else:
            selected = worker
            break

    waiting_workers[:0] = deferred
    return selected, discarded
