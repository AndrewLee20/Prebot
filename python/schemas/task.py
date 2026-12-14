
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class RobotTask(BaseModel):

    task_id: str

    order_uid: UUID
    order_id: int

    action: Literal["pick_and_place"] = "pick_and_place"

    item: Literal["cup", "straw"]

    size: Literal["S", "Tall", "Venti"] | None = None

    quantity: Literal[1] = 1

    target: str

    status: Literal[
        "pending",
        "running",
        "completed",
        "failed",
        "blocked"
    ] = "pending"

    retry_count: int = Field(default=0, ge=0)
    max_retries: int = Field(default=2, gt=0)

    @model_validator(mode="after")
    def validate_item_size(self):

        if self.item == "cup" and self.size is None:
            raise ValueError("Cup requires a valid size.")

        if self.item == "straw" and self.size is not None:
            raise ValueError("Straw must not have a size.")

        return self

    @property
    def object_id(self):

        if self.size:
            return f"{self.item}_{self.size}"

        return self.item
