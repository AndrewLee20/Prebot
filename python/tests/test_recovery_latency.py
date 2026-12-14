
import io
import unittest

from contextlib import redirect_stdout
from unittest.mock import patch

from core.latency_aware_runtime import (
    LatencyAwareRuntimeMixin
)

from core.recovery_latency import (
    RecoveryLatencyMixin
)

from evaluation.full_latency_benchmark import (
    FullLatencyBenchmarkRunner
)

from planner.optimized_replanning_manager import (
    OptimizedReplanningManager
)


class TestRecoveryLatency(unittest.TestCase):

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

        accounted_time = (
            metrics["robot_busy_sec"]
            + metrics["robot_idle_sec"]
            + metrics["planning_time_sec"]
            + metrics["recovery_decision_time_sec"]
        )

        self.assertAlmostEqual(
            metrics["total_elapsed_sec"],
            accounted_time,
            delta=0.05
        )

    # ==========================================
    # Mock 스케줄링 계획
    # ==========================================

    @staticmethod
    def mock_replan(
        orders,
        remaining_tasks,
        initial_waiting_times,
        elapsed_sec
    ):

        selected_tasks = list(
            remaining_tasks
        )

        return {

            "status":
                "plan_selected",

            "remaining_tasks":
                len(remaining_tasks),

            "llm_status":
                "skipped",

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
    # 1. 실패가 없는 정상 상황
    # ==========================================

    def test_no_recovery_latency(self):

        runner = FullLatencyBenchmarkRunner()

        with patch.object(
            LatencyAwareRuntimeMixin,
            "get_clock",
            return_value=0.0
        ):

            with patch.object(
                RecoveryLatencyMixin,
                "get_recovery_clock",

                side_effect=AssertionError(
                    "Recovery must not be called."
                )
            ) as recovery_clock:

                with redirect_stdout(
                    io.StringIO()
                ):

                    result = runner.run_one(
                        "normal",
                        "fifo"
                    )

        metrics = result["metrics"]

        recovery_clock.assert_not_called()

        self.assertEqual(
            metrics["recovery_decision_time_sec"],
            0.0
        )

        self.assertEqual(
            metrics["recovery_decision_count"],
            0
        )

        self.assertEqual(
            metrics["average_customer_wait_sec"],
            208.0
        )

        self.assertEqual(
            metrics["robot_busy_sec"],
            145.0
        )

        self.assert_integrity(metrics)

    # ==========================================
    # 2. 집기 실패 복구 시간 반영
    # ==========================================

    def test_pick_failure_recovery_latency(self):

        runner = FullLatencyBenchmarkRunner()

        # 복구 판단에 2초 소요된 상황
        with patch.object(
            LatencyAwareRuntimeMixin,
            "get_clock",
            return_value=0.0
        ):

            with patch.object(
                RecoveryLatencyMixin,
                "get_recovery_clock",
                side_effect=[0.0, 2.0]
            ):

                with redirect_stdout(
                    io.StringIO()
                ):

                    result = runner.run_one(
                        "pick_failed",
                        "fifo"
                    )

        metrics = result["metrics"]

        self.assertEqual(
            metrics["status"],
            "completed"
        )

        self.assertEqual(
            metrics["recovery_decision_time_sec"],
            2.0
        )

        self.assertEqual(
            metrics["recovery_decision_count"],
            1
        )

        self.assertEqual(
            metrics["robot_busy_sec"],
            148.0
        )

        self.assertEqual(
            metrics["last_completion_sec"],
            150.0
        )

        self.assertEqual(
            metrics["average_customer_wait_sec"],
            210.5
        )

        self.assertEqual(
            metrics["completed_tasks"],
            15
        )

        self.assertEqual(
            metrics["recovered_tasks"],
            1
        )

        self.assert_integrity(metrics)

    # ==========================================
    # 3. JEV 복구 판단 시간 반영
    # ==========================================

    def test_jev_recovery_latency(self):

        runner = FullLatencyBenchmarkRunner(
            optimized=True
        )

        def mock_jev_decide(state, questions):

            return {

                "model": "mock",

                "decisions": {

                    key: {

                        "action":
                            "retry_pick",

                        "confidence":
                            1.0,

                        "probabilities": {
                            "retry_pick": 1.0
                        }
                    }

                    for key in questions
                },

                "latency_ms":
                    500.0,

                "usage": {

                    "input_tokens": 0,

                    "output_tokens": 0
                }
            }

        with patch.object(
            OptimizedReplanningManager,
            "replan",
            side_effect=self.mock_replan
        ):

            with patch(
                "core.recovery_manager.JevDecisionMaker"
            ) as mock_jev:

                mock_jev.return_value.decide.side_effect = (
                    mock_jev_decide
                )

                with patch.object(
                    LatencyAwareRuntimeMixin,
                    "get_clock",
                    return_value=0.0
                ):

                    with patch.object(
                        RecoveryLatencyMixin,
                        "get_recovery_clock",
                        side_effect=[0.0, 0.5]
                    ):

                        with redirect_stdout(
                            io.StringIO()
                        ):

                            result = runner.run_one(
                                "pick_failed",
                                "ai"
                            )

        metrics = result["metrics"]

        mock_jev.return_value.decide.assert_called_once()

        self.assertEqual(
            metrics["jev_recovery_calls"],
            1
        )

        self.assertEqual(
            metrics["recovery_decision_time_sec"],
            0.5
        )

        self.assertEqual(
            metrics["recovery_decision_count"],
            1
        )

        self.assertEqual(
            metrics["robot_busy_sec"],
            148.0
        )

        self.assertEqual(
            metrics["last_completion_sec"],
            148.5
        )

        self.assertEqual(
            metrics["completed_tasks"],
            15
        )

        self.assertEqual(
            metrics["recovered_tasks"],
            1
        )

        self.assert_integrity(metrics)

    # ==========================================
    # 4. 안전 문제 발생 시 작업 중단
    # ==========================================

    def test_unsafe_workspace_recovery_latency(self):

        runner = FullLatencyBenchmarkRunner()

        with patch.object(
            LatencyAwareRuntimeMixin,
            "get_clock",
            return_value=0.0
        ):

            with patch.object(
                RecoveryLatencyMixin,
                "get_recovery_clock",
                side_effect=[0.0, 2.0]
            ):

                with redirect_stdout(
                    io.StringIO()
                ):

                    result = runner.run_one(
                        "unsafe_workspace",
                        "fifo"
                    )

        metrics = result["metrics"]

        self.assertEqual(
            metrics["status"],
            "halted"
        )

        self.assertEqual(
            metrics["completed_orders"],
            2
        )

        self.assertEqual(
            metrics["human_interventions"],
            1
        )

        self.assertEqual(
            metrics["robot_busy_sec"],
            23.0
        )

        self.assertEqual(
            metrics["recovery_decision_time_sec"],
            2.0
        )

        self.assertEqual(
            metrics["jev_recovery_calls"],
            0
        )

        self.assertFalse(
            result["report"]["robot_state"][
                "workspace_safe"
            ]
        )

        self.assert_integrity(metrics)


if __name__ == "__main__":

    unittest.main()
