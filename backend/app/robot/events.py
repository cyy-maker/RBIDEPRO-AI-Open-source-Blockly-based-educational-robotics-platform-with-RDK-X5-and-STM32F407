from collections import deque
from contextlib import suppress
import asyncio


class EventJournal:
    """Bounded replay plus sequence IDs; telemetry never evicts program output."""
    def __init__(self):
        self.seq = 0
        self.outputs = deque(maxlen=10_000)

    def publish(self, subscribers, robot_id, kind, data):
        if kind == "program_started":
            self.outputs.clear()
        if kind == "program_output":
            self.seq += 1
            data = {**data, "seq": self.seq}
        event = {"type": kind, "robot_id": robot_id, "data": data}
        if kind == "program_output":
            self.outputs.append(event)
        for queue in tuple(subscribers):
            if queue.full():
                # Slow clients reconnect to the bounded output journal.
                if kind == "telemetry":
                    continue
                with suppress(asyncio.QueueEmpty):
                    queue.get_nowait()
            queue.put_nowait(event)

    def replay(self, queue):
        for event in self.outputs:
            queue.put_nowait(event)
