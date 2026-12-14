
import heapq
import math

from copy import deepcopy
from dataclasses import dataclass
from itertools import count


@dataclass(frozen=True)
class RuntimeEvent:

    event_id: str

    event_type: str

    at_sec: float

    payload: dict


class EventManager:

    ALLOWED_EVENT_TYPES = {
        "order_received",
        "inventory_restocked",
        "tray_released"
    }

    def __init__(self):

        self.queue = []

        self.registered_events = {}

        self.processed_event_ids = set()

        self.history = []

        self.sequence = count()

    def submit(self, event: RuntimeEvent):

        if not event.event_id:

            raise ValueError("Missing event ID.")

        if event.event_type not in self.ALLOWED_EVENT_TYPES:

            raise ValueError("Unsupported event type.")

        if (
            not math.isfinite(event.at_sec)
            or event.at_sec < 0
        ):

            raise ValueError("Invalid event time.")

        # 동일한 이벤트의 중복 등록 방지
        existing = self.registered_events.get(
            event.event_id
        )

        if existing is not None:

            if existing != event:

                raise ValueError(
                    "Conflicting event ID."
                )

            return False

        # 외부에서 payload를 변경하지 못하도록 복사
        event = deepcopy(event)

        self.registered_events[
            event.event_id
        ] = event

        heapq.heappush(
            self.queue,

            (
                event.at_sec,
                next(self.sequence),
                event
            )
        )

        return True

    def next_event_time(self):

        if not self.queue:

            return None

        return self.queue[0][0]

    def pop_due(self, current_time):

        events = []

        while (
            self.queue
            and self.queue[0][0] <= current_time
        ):

            _, _, event = heapq.heappop(
                self.queue
            )

            if (
                event.event_id
                not in self.processed_event_ids
            ):

                events.append(event)

        return events

    def record_processed(
        self,
        event,
        processed_at,
        status,
        details=None
    ):

        if (
            event.event_id
            in self.processed_event_ids
        ):

            raise ValueError(
                "Event already processed."
            )

        self.processed_event_ids.add(
            event.event_id
        )

        self.history.append({

            "event_id": event.event_id,

            "event_type": event.event_type,

            "occurred_at_sec": event.at_sec,

            "processed_at_sec": processed_at,

            "processing_delay_sec": round(
                processed_at - event.at_sec,
                2
            ),

            "status": status,

            "payload": deepcopy(
                event.payload
            ),

            "details": deepcopy(
                details or {}
            )
        })
