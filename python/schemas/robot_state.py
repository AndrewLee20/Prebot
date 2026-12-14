
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator
)


ObjectID = Literal[
    "cup_S",
    "cup_Tall",
    "cup_Venti",
    "straw"
]

RobotStatus = Literal[
    "idle",
    "running",
    "paused",
    "error",
    "emergency_stopped"
]


class RobotState(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True
    )

    robot_id: str = "prebot_001"

    status: RobotStatus = "idle"

    workspace_safe: bool = Field(
        default=False,
        strict=True
    )

    emergency_stop: bool = Field(
        default=False,
        strict=True
    )

    current_task_id: str | None = None

    current_order_uid: str | None = None

    available_trays: list[str] = Field(
        default_factory=list
    )

    simulation_mode: bool = Field(
        default=True,
        strict=True
    )

    @model_validator(mode="after")
    def validate_trays(self):

        if len(self.available_trays) != len(
            set(self.available_trays)
        ):
            raise ValueError(
                "Duplicate available trays."
            )

        return self


class InventoryState(BaseModel):

    model_config = ConfigDict(
        extra="forbid"
    )

    stock: dict[
        ObjectID,
        int
    ]

    @model_validator(mode="after")
    def validate_stock(self):

        expected_objects = {
            "cup_S",
            "cup_Tall",
            "cup_Venti",
            "straw"
        }

        if set(self.stock) != expected_objects:

            raise ValueError(
                "Inventory must contain all object types."
            )

        if any(
            quantity < 0
            for quantity in self.stock.values()
        ):

            raise ValueError(
                "Inventory cannot be negative."
            )

        return self


class EnvironmentState(BaseModel):

    robot: RobotState

    inventory: InventoryState
