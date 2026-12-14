
import os
import json
import time

from dotenv import load_dotenv
from openai import OpenAI

from schemas.plan import PlanResponse
from planner.baseline_planner import BaselinePlanner
from planner.cost_calculator import CostCalculator


class LLMTaskPlanner:

    def __init__(self, calculator=None):

        load_dotenv()

        api_key = os.getenv("OPENAI_API_KEY")

        if not api_key:
            raise ValueError(
                "OPENAI_API_KEY is missing."
            )

        self.client = OpenAI(
            api_key=api_key,
            timeout=30.0,
            max_retries=1
        )

        self.model = os.getenv(
            "OPENAI_MODEL",
            "gpt-5.4-mini"
        )

        self.calculator = (
            calculator
            if calculator is not None
            else CostCalculator()
        )

        self.baseline = BaselinePlanner(
            self.calculator
        )

    def build_state(
        self,
        orders,
        tasks,
        initial_waiting_times
    ):

        grouped_tasks = (
            self.baseline.group_by_order(tasks)
        )

        order_information = []

        for order in orders:

            if order.orderUid not in grouped_tasks:
                continue

            order_tasks = grouped_tasks[
                order.orderUid
            ]

            order_uid = str(order.orderUid)

            order_information.append({
                "order_uid": order_uid,
                "order_id": order.orderId,

                "waiting_time_sec":
                    initial_waiting_times.get(
                        order_uid, 0.0
                    ),

                "estimated_processing_sec":
                    self.calculator.estimate_order_time(
                        order_tasks
                    ),

                "required_objects": [
                    task.object_id
                    for task in order_tasks
                ],

                "task_count": len(order_tasks)
            })

        return {
            "robot": "Prebot",

            "scheduling_mode":
                "order_level_non_preemptive",

            "processing_times_sec":
                self.calculator.PROCESSING_TIMES,

            "item_switch_cost_sec":
                self.calculator.ITEM_SWITCH_COST,

            "tray_switch_cost_sec":
                self.calculator.TRAY_SWITCH_COST,

            "orders": order_information
        }

    def validate_sequence(
        self,
        order_sequence,
        expected_uids
    ):

        # 주문 수 확인
        if len(order_sequence) != len(expected_uids):
            return False

        # 중복 주문 확인
        if len(order_sequence) != len(set(order_sequence)):
            return False

        # 누락되거나 존재하지 않는 주문 확인
        if set(order_sequence) != set(expected_uids):
            return False

        return True

    def generate_candidates(
        self,
        orders,
        tasks,
        initial_waiting_times
    ):

        if not tasks:
            return {
                "model": self.model,
                "latency_ms": 0.0,
                "usage": None,
                "candidates": {}
            }

        state = self.build_state(
            orders,
            tasks,
            initial_waiting_times
        )

        instructions = """
You are the task scheduling planner for Prebot,
a cafe consumables preparation robot.

Prebot prepares only:
- cup_S: 70ml espresso cup
- cup_Tall: 390ml cup
- cup_Venti: 480ml cup
- straw: for iced beverages only

The input contains verified orders and their
required robot tasks.

Your role is to propose appropriate order-level
scheduling candidates.

Mandatory rules:
1. Include every given order UID exactly once.
2. Never create or remove orders.
3. Complete one order before starting another.
4. Do not mix tasks across different orders.
5. Do not use object batching.
6. Do not modify the required objects or quantities.
7. Return only order sequences and their rationale.
8. Do not invent inventory, deadlines, or robot states.

Scheduling objectives:
- Reduce average customer waiting time.
- Avoid excessively delaying customers who
  have already waited a long time.
- Consider estimated order processing times.
- Consider object and tray switching overhead.
- Balance fairness and overall efficiency.

Generate up to three distinct, meaningful
scheduling candidates.

Do not force an alternative sequence when
the existing order is already appropriate.

Python will independently calculate all costs
and validate every candidate.
"""

        start_time = time.perf_counter()

        response = self.client.responses.parse(
            model=self.model,

            instructions=instructions,

            input=json.dumps(
                state,
                ensure_ascii=False
            ),

            text_format=PlanResponse,

            reasoning={"effort": "low"},

            max_output_tokens=2000,

            store=False
        )

        elapsed_ms = (
            time.perf_counter() - start_time
        ) * 1000

        parsed = response.output_parsed

        if parsed is None:
            raise RuntimeError(
                "LLM did not return a valid plan."
            )

        grouped_tasks = {
            str(uid): order_tasks
            for uid, order_tasks
            in self.baseline.group_by_order(
                tasks
            ).items()
        }

        expected_uids = list(
            grouped_tasks.keys()
        )

        valid_candidates = {}
        seen_sequences = set()

        for candidate in parsed.candidates[:3]:

            sequence = candidate.order_sequence

            if not self.validate_sequence(
                sequence,
                expected_uids
            ):
                continue

            signature = tuple(sequence)

            if signature in seen_sequences:
                continue

            seen_sequences.add(signature)

            plan = []

            for order_uid in sequence:
                plan.extend(
                    grouped_tasks[order_uid]
                )

            candidate_id = (
                f"llm_candidate_"
                f"{len(valid_candidates) + 1}"
            )

            valid_candidates[candidate_id] = {
                "name": candidate.name,
                "reason": candidate.reason,
                "order_sequence": sequence,
                "tasks": plan
            }

        usage = response.usage

        return {
            "model": response.model,

            "latency_ms": round(elapsed_ms, 2),

            "usage": {
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
                "total_tokens": usage.total_tokens
            } if usage else None,

            "candidates": valid_candidates
        }
