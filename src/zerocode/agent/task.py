"""Small in-memory task record for sequential terminal prompt runs."""

from dataclasses import dataclass
from enum import StrEnum


class TaskStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass(slots=True)
class Task:
    id: int
    prompt: str
    status: TaskStatus = TaskStatus.QUEUED
    result: str | None = None
    error: str | None = None
