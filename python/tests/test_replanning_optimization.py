
import io
import unittest

from contextlib import redirect_stdout
from unittest.mock import patch

from core.order_parser import OrderParser

from planner.cost_calculator import CostCalculator

from planner.transition_cost_calculator import (
    TransitionAwareCostCalculator
)

from planner.optimized_replanning_manager import (
    OptimizedReplanningManager
)

from evaluation.scenarios import build_scenario

from evaluation.benchmark_runner import BenchmarkRunner


class TestReplanningOptimization(unittest.TestCase):

    def setUp(self):

        scenario = build_scenario(
            "normal"
        )

        self.orders = scenario["orders"]

        self.tasks = OrderParser().parse_orders(
            self.orders
        )

    # ==========================================
    # 1. 초기 전환 비용 계산 검증
    # ==========================================

    def test_initial_transition_cost(self):

        calculator = (
            TransitionAwareCostCalculator()
        )

        previous_task = [
            task
            for task in self.tasks
            if task.order_id == 4
        ][-1]

        next_tasks = [
            task
            for task in self.tasks
            if task.order_id == 3
        ]

        calculator.set_previous_task(
            previous_task
        )

        metrics = calculator.evaluate(
            next_tasks
        )

        # 물품 전환 2초 + 트레이 전환 1초
        self.assertEqual(
            metrics["initial_transition_sec"],
            3.0
        )

        # 기존 38초 + 초기 전환 비용 3초
        self.assertEqual(
            metrics["total_completion_sec"],
            41.0
        )

        self.assertEqual(
            metrics["item_switches"],
            2
        )

        self.assertEqual(
            metrics["tray_switches"],
            1
        )

    # ==========================================
    # 2. 직전 작업이 없는 경우 검증
    # ==========================================

    def test_no_previous_task(self):

        original = CostCalculator()

        optimized = (
            TransitionAwareCostCalculator()
        )

        old_metrics = original.evaluate(
            self.tasks
        )

        new_metrics = optimized.evaluate(
            self.tasks
        )

        self.assertEqual(
            new_metrics["initial_transition_sec"],
            0.0
        )

        for key in (
            "total_completion_sec",
            "average_customer_wait_sec",
            "max_customer_wait_sec",
            "order_completion_times",
            "customer_waiting_times",
            "item_switches",
            "tray_switches"
        ):

            self.assertEqual(
                old_metrics[key],
                new_metrics[key]
            )

    # ==========================================
    # Mock 작업 계획 생성 함수
    # ==========================================

    @staticmethod
    def mock_replan(
        orders,
        remaining_tasks,
        initial_waiting_times,
        elapsed_sec
    ):

        # 기존 실제 AI 실험에서 선택한 순서
        priority = {
            1: 0,
            2: 1,
            4: 2,
            3: 3,
            6: 4
        }

        selected_tasks = sorted(
            remaining_tasks,

            key=lambda task: priority.get(
                task.order_id,
                100
            )
        )

        return {
            "status":
                "plan_selected",

            "remaining_tasks":
                len(remaining_tasks),

            "llm_status":
                "success",

            "llm_metadata":
                None,

            "selection": {
                "selection_method":
                    "mock",

                "jev_called":
                    False,

                "jev_result":
                    None
            },

            "selected_tasks":
                selected_tasks,

            "order_sequence": list(
                dict.fromkeys(
                    task.order_id
                    for task in selected_tasks
                )
            ),

            "latency_ms":
                0.0
        }

    # ==========================================
    # 3. 기존 작업 계획 재사용 검증
    # ==========================================

    def test_plan_cache_reuse(self):

        runner = BenchmarkRunner(
            optimized=True
        )

        with patch.object(
            OptimizedReplanningManager,
            "replan",
            side_effect=self.mock_replan
        ) as mock_planner:

            with redirect_stdout(
                io.StringIO()
            ):

                result = runner.run_one(
                    "long_first",
                    "ai"
                )

        report = result["report"]

        metrics = result["metrics"]

        actual_sequence = [
            execution["order_id"]

            for execution
            in report["execution_history"]
        ]

        # 기존 AI가 선택한 주문 순서 유지
        self.assertEqual(
            actual_sequence,
            [1, 2, 4, 3]
        )

        # 최초 계획 수립 한 번만 호출
        self.assertEqual(
            mock_planner.call_count,
            1
        )

        self.assertEqual(
            metrics["plan_cache_hits"],
            3
        )

        self.assertEqual(
            metrics["fresh_planning_rounds"],
            1
        )

        self.assertEqual(
            metrics["completed_tasks"],
            15
        )

        self.assertEqual(
            metrics["average_customer_wait_sec"],
            219.0
        )

        self.assertEqual(
            metrics["max_customer_wait_sec"],
            344.0
        )

        self.assertEqual(
            metrics["robot_busy_sec"],
            145.0
        )

        self.assertTrue(
            metrics["inventory_consistent"]
        )

        self.assertEqual(
            metrics["duplicate_completions"],
            0
        )

        self.assertEqual(
            metrics["remaining_reserved"],
            0
        )

        self.assertEqual(
            result["runtime_version"],
            "optimized_v2"
        )

    # ==========================================
    # 4. 주문 2건 이하 GPT 호출 생략 검증
    # ==========================================

    def test_two_orders_skip_llm(self):

        calculator = (
            TransitionAwareCostCalculator()
        )

        replanner = OptimizedReplanningManager(
            calculator
        )

        orders = [
            order
            for order in self.orders
            if order.orderId in (3, 4)
        ]

        tasks = [
            task
            for task in self.tasks
            if task.order_id in (3, 4)
        ]

        waiting_times = {
            str(order.orderUid): 0.0
            for order in orders
        }

        # 실제 JEV 호출 대신 Mock 사용
        with patch.object(
            replanner.selector,
            "select",
            return_value={
                "selected_candidate":
                    "fifo",

                "selection_method":
                    "mock"
            }
        ) as mock_selector:

            # GPT 호출이 발생하면 테스트에서 감지
            with patch(
                "planner.replanning_manager.LLMTaskPlanner",

                side_effect=AssertionError(
                    "LLM must not be called."
                )
            ) as mock_llm:

                result = replanner.replan(
                    orders=orders,

                    remaining_tasks=tasks,

                    initial_waiting_times=(
                        waiting_times
                    ),

                    elapsed_sec=0.0
                )

        # GPT 호출이 없어야 함
        self.assertEqual(
            mock_llm.call_count,
            0
        )

        self.assertEqual(
            result["status"],
            "plan_selected"
        )

        self.assertEqual(
            result["llm_status"],
            "skipped"
        )

        # 실제 생성된 전체 후보 확인
        candidates = (
            mock_selector.call_args.kwargs[
                "candidates"
            ]
        )

        sequences = {
            tuple(
                dict.fromkeys(
                    task.order_id
                    for task in plan["tasks"]
                )
            )

            for plan in candidates.values()
        }

        # 가능한 두 가지 순서 모두 생성
        self.assertEqual(
            sequences,
            {
                (3, 4),
                (4, 3)
            }
        )

    # ==========================================
    # 5. 신규 주문 접수 시 캐시 무효화 검증
    # ==========================================

    def test_new_order_invalidates_cache(self):

        runner = BenchmarkRunner(
            optimized=True
        )

        with patch.object(
            OptimizedReplanningManager,
            "replan",
            side_effect=self.mock_replan
        ) as mock_planner:

            with redirect_stdout(
                io.StringIO()
            ):

                result = runner.run_one(
                    "dynamic_arrival",
                    "ai"
                )

        report = result["report"]

        metrics = result["metrics"]

        reasons = [
            record["reason"]

            for record
            in report["cache_invalidation_history"]
        ]

        # 신규 주문으로 기존 계획 무효화
        self.assertIn(
            "order_received",
            reasons
        )

        # 최초 계획 + 신규 주문 반영 후 재계획
        self.assertGreaterEqual(
            mock_planner.call_count,
            2
        )

        self.assertEqual(
            metrics["completed_orders"],
            5
        )

        self.assertEqual(
            metrics["completed_tasks"],
            16
        )

        self.assertTrue(
            metrics["inventory_consistent"]
        )

        self.assertEqual(
            metrics["duplicate_completions"],
            0
        )

        self.assertEqual(
            metrics["remaining_reserved"],
            0
        )


if __name__ == "__main__":

    unittest.main()
