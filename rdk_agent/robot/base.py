from abc import ABC, abstractmethod
from typing import Any, Awaitable, Callable


Emitter = Callable[[str, dict[str, Any]], Awaitable[None]]


class Chassis(ABC):
    @abstractmethod
    async def start_program(self, program: dict[str, Any], run_id: str | None, emit: Emitter) -> None: ...

    @abstractmethod
    async def stop(self, run_id: str | None, emit: Emitter | None = None, reason: str = "user") -> None: ...

    @abstractmethod
    def telemetry(self) -> dict[str, Any]: ...
