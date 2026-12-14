
import time

from planner.baseline_planner import BaselinePlanner
from planner.cost_calculator import CostCalculator
from planner.llm_planner import LLMTaskPlanner
from planner.strategy_selector import StrategySelector

from core.constraint_filter import ConstraintFilter


class ReplanningManager:

    def __init__(self, calculator=None):

        self.calculator = (
            calculator
            if calculator is not None
            else CostCalculator()
        )

        self.baseline = BaselinePlanner(
            self.calculator
        )

        self.selector = StrategySelector(
            self.calculator
        )

        self.constraint_filter = ConstraintFilter()

    def replan(
        self,
        orders,
        remaining_tasks,
        initial_waiting_times,
        elapsed_sec
    ):

        start_time = time.perf_counter()

        result = {
            "status": None,

            "remaining_tasks": len(
                remaining_tasks
            ),

            "llm_status": "not_called",

            "llm_metadata": None,

            "selection": None,

            "selected_tasks": [],

            "latency_ms": 0.0
        }

        # 남은 작업이 없는 경우
        if not remaining_tasks:

            result["status"] = "no_remaining_tasks"

            return result

        # 완료 또는 보류된 작업이 포함되어서는 안 됨
        if any(
            task.status != "pending"
            for task in remaining_tasks
        ):

            raise ValueError(
                "Replanning requires pending tasks only."
            )

        valid, reason = (
            self.constraint_filter.validate_plan(
                remaining_tasks,
                remaining_tasks
            )
        )

        if not valid:

            raise ValueError(reason)

        # 남은 주문 추출
        remaining_uids = {
            task.order_uid
            for task in remaining_tasks
        }

        remaining_orders = [
            order
            for order in orders
            if order.orderUid in remaining_uids
        ]

        if {
            order.orderUid
            for order in remaining_orders
        } != remaining_uids:

            raise ValueError(
                "Missing remaining order information."
            )

        # 기존 대기 시간에 현재까지의 가상 실행 시간 반영
        updated_waiting_times = {

            str(order.orderUid): (
                initial_waiting_times[
                    str(order.orderUid)
                ]
                + elapsed_sec
            )

            for order in remaining_orders
        }

        result["updated_waiting_times"] = (
            updated_waiting_times
        )

        # FIFO / SJF 후보 생성
        candidates = {}

        for name, plan in (
            self.baseline.generate_candidates(
                remaining_tasks
            ).items()
        ):

            candidates[name] = {
                "name": name,

                "reason":
                    "Baseline replanning strategy.",

                "tasks": plan
            }

        # 남은 주문이 여러 건이면 LLM 후보 생성
        if len(remaining_orders) > 1:

            try:

                llm_planner = LLMTaskPlanner(
                    self.calculator
                )

                llm_result = (
                    llm_planner.generate_candidates(
                        remaining_orders,

                        remaining_tasks,

                        updated_waiting_times
                    )
                )

                result["llm_status"] = "success"

                result["llm_metadata"] = {
                    "model": llm_result["model"],

                    "latency_ms":
                        llm_result["latency_ms"],

                    "usage": llm_result["usage"]
                }

                candidates.update(
                    llm_result["candidates"]
                )

            except Exception as error:

                result["llm_status"] = "failed"

                result["llm_error_type"] = (
                    type(error).__name__
                )

        else:

            result["llm_status"] = "skipped"

        # 기존 JEV 전략 선택 모듈 재사용
        selection = self.selector.select(
            candidates,

            remaining_tasks,

            updated_waiting_times
        )

        result["selection"] = selection

        selected_id = selection[
            "selected_candidate"
        ]

        if selected_id is None:

            result["status"] = "held"

        else:

            selected_plan = candidates[
                selected_id
            ]["tasks"]

            # 최종 작업 계획 검증
            valid, reason = (
                self.constraint_filter.validate_plan(
                    selected_plan,
                    remaining_tasks
                )
            )

            if not valid:

                raise ValueError(reason)

            result["status"] = "plan_selected"

            result["selected_tasks"] = (
                selected_plan
            )

            result["order_sequence"] = list(
                dict.fromkeys(
                    task.order_id
                    for task in selected_plan
                )
            )

        result["latency_ms"] = round(
            (
                time.perf_counter()
                - start_time
            ) * 1000,
            2
        )

        return result
