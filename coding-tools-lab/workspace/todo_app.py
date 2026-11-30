"""Tiny task API workspace used by the tool experiment."""


def add_task(title: str) -> dict:
    """Return a task record. Implement this function during the experiment."""
    raise NotImplementedError


def list_tasks() -> list[dict]:
    """Return task records. Implement this function during the experiment."""
    raise NotImplementedError
