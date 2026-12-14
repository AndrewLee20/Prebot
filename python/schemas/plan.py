
from pydantic import BaseModel


class PlanCandidate(BaseModel):

    name: str

    order_sequence: list[str]

    reason: str


class PlanResponse(BaseModel):

    candidates: list[PlanCandidate]
