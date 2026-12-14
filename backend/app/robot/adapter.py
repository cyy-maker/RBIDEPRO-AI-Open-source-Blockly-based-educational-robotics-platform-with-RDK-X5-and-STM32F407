from abc import ABC, abstractmethod
import asyncio
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.models.ir import RobotIR


class RobotAdapter(ABC):
    """API 和 WebSocket 仅依赖此接口，不依赖具体硬件。"""

    @abstractmethod
    def telemetry(self) -> dict[str, Any]: ...

    async def get_state(self) -> dict[str, Any]:
        return self.telemetry()

    @abstractmethod
    async def start(self, ir: "RobotIR") -> None: ...

    async def start_program(self, ir: "RobotIR", run_id: str | None = None) -> None:
        await self.start(ir)

    @abstractmethod
    async def stop(self) -> None: ...

    @abstractmethod
    async def reset(self) -> None: ...

    @abstractmethod
    def summary(self) -> dict[str, Any]: ...

    @abstractmethod
    def subscribe(self) -> asyncio.Queue: ...

    @abstractmethod
    def unsubscribe(self, queue: asyncio.Queue) -> None: ...

    @abstractmethod
    def publish_event(self, event: str, data: dict[str, Any]) -> None: ...

    @abstractmethod
    async def close(self) -> None: ...

    async def shutdown(self) -> None:
        await self.close()
