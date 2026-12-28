"""Sample Task Tracker CLI."""

from utils import format_task

def list_tasks(tasks: list[str]) -> list[str]:
    return [format_task(i + 1, t) for i, t in enumerate(tasks)]
