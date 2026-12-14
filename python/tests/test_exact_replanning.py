
import io
import unittest

from contextlib import redirect_stdout
from unittest.mock import patch

from core.order_parser import OrderParser

from evaluation.scenarios import build_scenario

from evaluation.full_latency_benchmark import (
    FullLatencyBenchmarkRunner
)

from planner.optimized_replanning_manager import (
    OptimizedReplanningManager
)

from planner.transition_cost_calculator import (
    TransitionAwareCostCalculator
)

from planner.replanning_manager import (
    ReplanningManager
)

from core.rule_based_recovery_manager import (
    RuleBasedRecoveryManager
)


class TestExactReplanning(unittest.TestCase):

    # ==========================================
    # 1. 실제 단일 주문 재계획
    # ==========================================

    def test_single_order_exact_replanning(self):

        scenario = build_scenario("normal")

        orders = scenario["orders"]

        tasks = OrderParser().parse_orders(
            orders
        )

        remaining_orders = [
            order
            for order in orders
            if order.orderId == 4
        ]

        remaining_tasks = [
            task
            for task in tasks
            if task.order_id == 4
        ]

        calculator = (
            TransitionAwareCostCalculator()
        )

        replanner = (
            OptimizedReplanningManager(
                calculator
            )
        )

        # 실제 단일 주문 재계획 실행
        # GPT 기반 재계획은 호출되면 안 됨
        with patch.object(
            ReplanningManager,
            "replan",

            side_effect=AssertionError(
                "LLM replanning must not be called."
            )
        ) as llm_replanner:

            result = replanner.replan(
                orders=remaining_orders,

                remaining_tasks=remaining_tasks,

                initial_waiting_times={
                    str(order.orderUid): 60.0
                    for order in remaining_orders
                },

                elapsed_sec=66.0
            )

        llm_replanner.assert_not_called()

        self.assertEqual(
            result["status"],
            "plan_selected"
        )

        self.assertEqual(
            result["generation_method"],
            "exact_small_search"
        )

        self.assertEqual(
            result["order_sequence"],
            [4]
        )

        self.assertEqual(
            len(result["selected_tasks"]),
            9
        )

        self.assertEqual(
            result["llm_status"],
            "skipped"
        )

        self.assertFalse(
            result["selection"]["jev_called"]
        )

        self.assertEqual(
            result["selection"][
                "unique_candidate_count"
            ],
            1
        )

        self.assertEqual(

            [
                task.task_id
                for task in result["selected_tasks"]
            ],

            [
                task.task_id
                for task in remaining_tasks
            ]
        )

    # ==========================================
    # 외부 AI 호출 없는 최초 계획 생성
    # ==========================================

    @staticmethod
    def mock_large_replan(
        orders,
        remaining_tasks,
        initial_waiting_times,
        elapsed_sec
    ):

        selected_tasks = sorted(
            remaining_tasks,
            key=lambda task: task.order_id
        )

        return {
            "status": "plan_selected",

            "remaining_tasks":
                len(remaining_tasks),

            "llm_status": "skipped",

            "llm_metadata": None,

            "selection": {
                "selection_method": "mock",
                "jev_called": False,
                "jev_result": None
            },

            "selected_tasks": selected_tasks,

            "order_sequence": list(
                dict.fromkeys(
                    task.order_id
                    for task in selected_tasks
                )
            ),

            "latency_ms": 0.0
        }

    # ==========================================
    # Mock JEV 복구 판단
    # ==========================================

    @staticmethod
    def mock_recovery_decision(state, questions):

        if state["failure_type"] == "pick_failed":

            action = "retry_pick"

        else:

            action = "replace_object"

        return {

            "model": "mock",

            "decisions": {

                key: {

                    "action": action,

                    "confidence": 1.0,

                    "probabilities": {
                        action: 1.0
                    }
                }

                for key in questions
            },

            "latency_ms": 0.0,

            "usage": {
                "input_tokens": 0,
                "output_tokens": 0
            }
        }

    # ==========================================
    # 2. 실패 복구 이후 실제 재계획 검증
    # ==========================================

    def run_recovery_scenario(self, scenario_name):

        runner = FullLatencyBenchmarkRunner(
            optimized=True
        )

        # 최초 대규모 주문 계획만 Mock 처리
        # OptimizedReplanningManager의 소규모
        # 주문 처리 로직은 실제 코드 실행
        with patch.object(
            ReplanningManager,
            "replan",
            side_effect=self.mock_large_replan
        ) as large_replanner:

            with patch(
                "core.recovery_manager.JevDecisionMaker"
            ) as mock_jev:

                mock_jev.return_value.decide.side_effect = (
                    self.mock_recovery_decision
                )

                with redirect_stdout(
                    io.StringIO()
                ):

                    result = runner.run_one(
                        scenario_name,
                        "ai"
                    )

        large_replanner.assert_called_once()

        mock_jev.return_value.decide.assert_called_once()

        metrics = result["metrics"]

        report = result["report"]

        self.assertEqual(
            metrics["status"],
            "completed",
            msg=report["stop_reason"]
        )

        self.assertEqual(
            metrics["completed_orders"],
            4
        )

        self.assertEqual(
            metrics["completed_tasks"],
            15
        )

        self.assertEqual(
            metrics["recovered_tasks"],
            1
        )

        self.assertEqual(
            metrics["jev_recovery_calls"],
            1
        )

        self.assertGreaterEqual(
            metrics["plan_cache_invalidations"],
            1
        )

        self.assertGreaterEqual(
            metrics["fresh_planning_rounds"],
            2
        )

        self.assertTrue(
            metrics["inventory_consistent"]
        )

        self.assertTrue(
            metrics["time_accounting_consistent"]
        )

        self.assertEqual(
            metrics["duplicate_completions"],
            0
        )

        # 마지막 주문의 실제 Exact Search 확인
        last_plan = report["planning_history"][-1]

        self.assertEqual(
            last_plan["selected_order_id"],
            4
        )

        self.assertEqual(
            last_plan["generation_method"],
            "exact_small_search"
        )

        self.assertFalse(
            last_plan["selection"]["jev_called"]
        )

        return result

    # ==========================================
    # 3. 집기 실패 이후 재계획
    # ==========================================

    def test_pick_failed_then_exact_replanning(self):

        result = self.run_recovery_scenario(
            "pick_failed"
        )

        self.assertEqual(
            result["metrics"]["robot_busy_sec"],
            148.0
        )

    # ==========================================
    # 4. 물품 파손 이후 재계획
    # ==========================================

    def test_object_damaged_then_exact_replanning(self):

        result = self.run_recovery_scenario(
            "object_damaged"
        )

        self.assertEqual(
            result["metrics"]["robot_busy_sec"],
            150.0
        )

        self.assertEqual(
            result["metrics"]["replacement_count"],
            1
        )


if __name__ == "__main__":

    unittest.main()
