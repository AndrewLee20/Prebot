
from datetime import date, time
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class Supply(BaseModel):

    item: Literal[
        "cup",
        "lid",
        "straw",
        "wet_tissue",
        "fork"
    ]

    size: Literal["S", "BASIC", "Tall", "Venti"] | None = None
    quantity: int = Field(gt=0, strict=True)

    @model_validator(mode="after")
    def validate_size(self):

        if self.item in {"cup", "lid"}:
            if self.size is None:
                raise ValueError(
                    f"{self.item} requires a size."
                )

        elif self.size is not None:
            raise ValueError(
                f"{self.item} does not require a size."
            )

        return self


class OrderItem(BaseModel):

    menu: str = Field(min_length=1)
    temperature: Literal["ICE", "HOT"]
    size: Literal["S", "BASIC", "Tall", "Venti"]
    quantity: int = Field(gt=0, strict=True)


class OrderPayload(BaseModel):

    schemaVersion: Literal[1]
    orderUid: UUID
    orderId: int = Field(gt=0, strict=True)

    orderDate: date
    orderTime: time

    orderType: Literal["for_here", "takeout"]

    supplies: list[Supply] = Field(min_length=1)
    items: list[OrderItem] = Field(min_length=1)
