
from typing import Literal
from datetime import datetime, timezone
from uuid import uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator
)


ExecutionStatus = Literal[
    "success",
    "failure"
]


FailureType = Literal[
    "pick_failed",
    "object_dropped",
    "object_damaged",
    "placement_failed",
    "workspace_unsafe",
    "robot_error"
]


EventType = Literal[
    "plan_started",
    "task_started",
    "task_completed",
    "task_failed",
    "plan_completed",
    "plan_paused",
    "recovery_requested",
    "recovery_decided",
    "object_replaced",
    "task_retried",
    "order_held",
    "human_requested",
    "plan_resumed",
    "inventory_released",
    "replanning_started",
    "replanning_completed",
    "replanning_failed"
]


class ExecutionResult(BaseModel):

    model_config = ConfigDict(
        extra="forbid"
    )

    task_id: str

    status: ExecutionStatus

    duration_sec: float = Field(
        ge=0,
        allow_inf_nan=False
    )

    failure_type: FailureType | None = None

    object_consumed: bool = Field(
        default=False,
        strict=True
    )

    object_reusable: bool = Field(
        default=True,
        strict=True
    )

    message: str = ""

    @model_validator(mode="after")
    def validate_result(self):

        if self.status == "success":

            if self.failure_type is not None:

                raise ValueError(
                    "Successful execution cannot "
                    "have a failure type."
                )

            if not self.object_consumed:

                raise ValueError(
                    "Successful execution must "
                    "consume one reserved object."
                )

        else:

            if self.failure_type is None:

                raise ValueError(
                    "Failed execution requires "
                    "a failure type."
                )

        if (
            self.object_consumed
            and self.object_reusable
        ):

            raise ValueError(
                "Consumed objects cannot be reusable."
            )

        return self


class ExecutionEvent(BaseModel):

    event_id: str = Field(
        default_factory=lambda: str(uuid4())
    )

    timestamp: datetime = Field(
        default_factory=lambda:
            datetime.now(timezone.utc)
    )

    event_type: EventType

    task_id: str | None = None

    order_uid: str | None = None

    order_id: int | None = None

    details: dict = Field(
        default_factory=dict
    )
