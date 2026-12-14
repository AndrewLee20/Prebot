
import os
import time

from dotenv import load_dotenv
from typesafe_sdk import TypeSafeClient

from planner.prompts import RECOVERY_QUESTIONS


class JevDecisionMaker:

    def __init__(self, model="jev-preview"):
        load_dotenv()

        api_key = os.getenv("TYPESAFE_API_KEY")

        if not api_key:
            raise ValueError(
                "TYPESAFE_API_KEY가 설정되지 않았습니다."
            )

        self.client = TypeSafeClient(api_key=api_key)
        self.model = model

    def decide(self, state, questions):
        start_time = time.perf_counter()

        response = self.client.system_one(
            model=self.model,
            state=state,
            questions=questions
        )

        elapsed_ms = (
            time.perf_counter() - start_time
        ) * 1000

        decisions = {}

        for key, answer in response.answers.items():
            decisions[key] = {
                "action": answer.choice,
                "confidence": answer.confidence,
                "probabilities": dict(answer.probabilities)
            }

        return {
            "model": response.model,
            "decisions": decisions,
            "latency_ms": round(elapsed_ms, 2),
            "usage": {
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens
            }
        }

    def decide_recovery(self, state):
        return self.decide(
            state=state,
            questions=RECOVERY_QUESTIONS
        )
