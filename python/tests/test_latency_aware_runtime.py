
import io
import unittest

from contextlib import redirect_stdout

from itertools import count

from unittest.mock import patch

from core.latency_aware_runtime import (
    LatencyAwareRuntimeMixin
)

from evaluation.latency_benchmark import (
    LatencyBenchmarkRunner
)

from planner.optimized_replanning_manager import (
    OptimizedReplanningManager
)


class TestLatencyAwareRuntime(unittest.TestCase):

    # ==========================================
    # Mock AI 작업 계획
    # ==========================================

    @staticmethod
    def mock_replan(
        orders,
        remaining_tasks,
        initial_waiting_times,
        elapsed_sec
    ):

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
    # 공통 무결성 검증
    # ==========================================

    def assert_integrity(self, metrics):

        self.assertTrue(
            metrics["inventory_consistent"]
        )

        self.assertTrue(
            metrics["completed_id_consistent"]
        )

        self.assertEqual(
            metrics["duplicate_completions"],
            0
        )

        self.assertEqual(
            metrics["negative_inventory_count"],
            0
        )

        self.assertFalse(
            metrics["physical_execution_authorized"]
        )

        self.assertTrue(
            metrics["time_accounting_consistent"]
        )

    # ==========================================
    # 1. 지연 시간이 0초인 경우
    # ==========================================

    def test_zero_latency_fifo(self):

        runner = LatencyBenchmarkRunner()

        with patch.object(

            LatencyAwareRuntimeMixin,

            "get_clock",

            return_value=0.0
        ):

            with redirect_stdout(
                io.StringIO()
            ):

                result = runner.run_one(

                    "normal",

                    "fifo"
                )

        metrics = result["metrics"]

        self.assertEqual(
            metrics["planning_time_sec"],
            0.0
        )

        self.assertEqual(
            metrics["average_customer_wait_sec"],
            208.0
        )

        self.assertEqual(
            metrics["max_customer_wait_sec"],
            248.0
        )

        self.assertEqual(
            metrics["robot_busy_sec"],
            145.0
        )

        self.assert_integrity(metrics)

    # ==========================================
    # 2. AI 판단 시간 6초 반영
    # ==========================================

    def test_ai_planning_latency(self):

        runner = LatencyBenchmarkRunner(
            optimized=True
        )

        # 최초 계획 수립에 6초 소요
        # 이후 캐시 검증은 0초로 가정
        clock_values = [

            0.0, 6.0,

            6.0, 6.0,

            6.0, 6.0,

            6.0, 6.0
        ]

        with patch.object(

            OptimizedReplanningManager,

            "replan",

            side_effect=self.mock_replan
        ) as mock_planner:

            with patch.object(

                LatencyAwareRuntimeMixin,

                "get_clock",

                side_effect=clock_values
            ):

                with redirect_stdout(
                    io.StringIO()
                ):

                    result = runner.run_one(

                        "long_first",

                        "ai"
                    )

        metrics = result["metrics"]

        self.assertEqual(
            mock_planner.call_count,
            1
        )

        self.assertEqual(
            metrics["planning_time_sec"],
            6.0
        )

        # 기존 평균 219초 + 판단 시간 6초
        self.assertEqual(
            metrics["average_customer_wait_sec"],
            225.0
        )

        # 기존 최대 344초 + 판단 시간 6초
        self.assertEqual(
            metrics["max_customer_wait_sec"],
            350.0
        )

        # 로봇 작업 시간은 변경되지 않음
        self.assertEqual(
            metrics["robot_busy_sec"],
            145.0
        )

        self.assertEqual(
            metrics["last_completion_sec"],
            151.0
        )

        self.assertEqual(
            metrics["plan_cache_hits"],
            3
        )

        self.assertEqual(
            metrics["completed_orders"],
            4
        )

        self.assert_integrity(metrics)

    # ==========================================
    # 3. AI 판단 도중 신규 주문 접수
    # ==========================================

    def test_order_arrival_during_planning(self):

        runner = LatencyBenchmarkRunner(
            optimized=True
        )

        # 최초 AI 판단에 60초 소요
        # dynamic_arrival 시나리오의
        # 신규 주문은 50초에 접수됨
        clock_values = iter(
            [0.0, 60.0]
        )

        def mock_clock():

            return next(
                clock_values,
                60.0
            )

        with patch.object(

            OptimizedReplanningManager,

            "replan",

            side_effect=self.mock_replan
        ) as mock_planner:

            with patch.object(

                LatencyAwareRuntimeMixin,

                "get_clock",

                side_effect=mock_clock
            ):

                with redirect_stdout(
                    io.StringIO()
                ):

                    result = runner.run_one(

                        "dynamic_arrival",

                        "ai"
                    )

        report = result["report"]

        metrics = result["metrics"]

        self.assertEqual(
            metrics["status"],
            "completed"
        )

        self.assertEqual(
            metrics["planning_time_sec"],
            60.0
        )

        self.assertGreaterEqual(
            metrics["discarded_plans"],
            1
        )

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

        received_events = [

            event

            for event in report[
                "external_event_history"
            ]

            if event["event_type"]
            == "order_received"
        ]

        self.assertEqual(
            len(received_events),
            1
        )

        self.assertEqual(

            received_events[0][
                "occurred_at_sec"
            ],

            50.0
        )

        self.assertEqual(

            received_events[0][
                "processed_at_sec"
            ],

            60.0
        )

        # 실제 주문 실행 전 신규 주문 처리
        first_execution = (
            report["execution_history"][0]
        )

        self.assertGreaterEqual(

            first_execution[
                "started_at_sec"
            ],

            60.0
        )

        self.assert_integrity(metrics)

    # ==========================================
    # 4. 판단 시간 누적 및 시간 일관성
    # ==========================================

    def test_multiple_planning_durations(self):

        runner = LatencyBenchmarkRunner()

        # 매 계획 수립에 2초 소요
        clock = count(
            start=0.0,
            step=2.0
        )

        with patch.object(

            LatencyAwareRuntimeMixin,

            "get_clock",

            side_effect=lambda: next(clock)
        ):

            with redirect_stdout(
                io.StringIO()
            ):

                result = runner.run_one(

                    "normal",

                    "fifo"
                )

        metrics = result["metrics"]

        # 주문 4건 × 계획 판단 2초
        self.assertEqual(
            metrics["planning_time_sec"],
            8.0
        )

        self.assertEqual(
            metrics["robot_busy_sec"],
            145.0
        )

        self.assertEqual(
            metrics["last_completion_sec"],
            153.0
        )

        self.assertEqual(
            metrics["average_customer_wait_sec"],
            213.0
        )

        self.assertEqual(
            metrics["max_customer_wait_sec"],
            250.0
        )

        self.assert_integrity(metrics)


if __name__ == "__main__":

    unittest.main()
