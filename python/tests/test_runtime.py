
import io
import unittest

from contextlib import redirect_stdout

from unittest.mock import patch

from core.event_manager import (
    EventManager,
    RuntimeEvent
)

from evaluation.benchmark_runner import (
    BenchmarkRunner
)


class TestPrebotRuntime(unittest.TestCase):

    def setUp(self):

        self.runner = BenchmarkRunner()

    def run_case(
        self,
        scenario,
        strategy="fifo"
    ):

        # 테스트 중 상세 터미널 로그 숨김
        with redirect_stdout(io.StringIO()):

            return self.runner.run_one(
                scenario,
                strategy
            )

    def assert_integrity(self, result):

        metrics = result["metrics"]

        self.assertTrue(
            metrics["inventory_consistent"]
        )

        self.assertTrue(
            metrics["completed_id_consistent"]
        )

        self.assertEqual(
            metrics["negative_inventory_count"],
            0
        )

        self.assertEqual(
            metrics["duplicate_completions"],
            0
        )

        self.assertFalse(
            metrics[
                "physical_execution_authorized"
            ]
        )

    # 정상 작업 실행
    def test_normal_fifo(self):

        result = self.run_case("normal")

        metrics = result["metrics"]

        self.assertEqual(
            metrics["status"],
            "completed"
        )

        self.assertEqual(
            metrics["completed_tasks"],
            15
        )

        self.assertEqual(
            metrics["completed_orders"],
            4
        )

        self.assertEqual(
            metrics["robot_busy_sec"],
            145.0
        )

        self.assertEqual(
            metrics["remaining_reserved"],
            0
        )

        self.assert_integrity(result)

    # FIFO와 SJF의 실제 순서 차이
    def test_long_first_scheduling(self):

        fifo = self.run_case(
            "long_first",
            "fifo"
        )

        sjf = self.run_case(
            "long_first",
            "sjf"
        )

        fifo_first = fifo["report"][
            "planning_history"
        ][0]["selected_order_id"]

        sjf_first = sjf["report"][
            "planning_history"
        ][0]["selected_order_id"]

        self.assertEqual(fifo_first, 4)

        self.assertNotEqual(sjf_first, 4)

        self.assertLess(
            sjf["metrics"][
                "average_customer_wait_sec"
            ],

            fifo["metrics"][
                "average_customer_wait_sec"
            ]
        )

        self.assert_integrity(fifo)
        self.assert_integrity(sjf)

    # 집기 실패 후 규칙 기반 재시도
    def test_pick_failure_recovery(self):

        result = self.run_case(
            "pick_failed"
        )

        metrics = result["metrics"]

        self.assertEqual(
            metrics["completed_tasks"],
            15
        )

        self.assertEqual(
            metrics["failure_events"],
            1
        )

        self.assertEqual(
            metrics["execution_attempts"],
            16
        )

        self.assertEqual(
            metrics["recovered_tasks"],
            1
        )

        self.assertEqual(
            metrics["robot_busy_sec"],
            148.0
        )

        self.assertEqual(
            metrics["wasted_objects"],
            0
        )

        self.assertEqual(
            metrics["jev_total_calls"],
            0
        )

        self.assert_integrity(result)

    # 물품 파손 및 대체 재고 예약
    def test_damaged_object_replacement(self):

        result = self.run_case(
            "object_damaged"
        )

        metrics = result["metrics"]

        self.assertEqual(
            metrics["completed_tasks"],
            15
        )

        self.assertEqual(
            metrics["replacement_count"],
            1
        )

        self.assertEqual(
            metrics["wasted_objects"],
            1
        )

        self.assertEqual(
            metrics["robot_busy_sec"],
            150.0
        )

        self.assertEqual(
            result["report"]["inventory"][
                "stock"
            ]["cup_Venti"],

            12
        )

        self.assert_integrity(result)

    # 대체 재고 부족 및 보충 후 재활성화
    def test_replacement_shortage(self):

        result = self.run_case(
            "replacement_shortage"
        )

        metrics = result["metrics"]

        self.assertEqual(
            metrics["completed_tasks"],
            15
        )

        self.assertEqual(
            metrics["reactivated_orders"],
            1
        )

        self.assertEqual(
            metrics["wasted_objects"],
            1
        )

        self.assertEqual(
            metrics["remaining_reserved"],
            0
        )

        self.assert_integrity(result)

    # 실행 중 신규 주문 접수
    def test_dynamic_arrival(self):

        result = self.run_case(
            "dynamic_arrival"
        )

        metrics = result["metrics"]

        self.assertEqual(
            metrics["completed_orders"],
            5
        )

        self.assertEqual(
            metrics["completed_tasks"],
            16
        )

        self.assert_integrity(result)

    # 안전 문제 발생 시 전체 작업 정지
    def test_unsafe_workspace(self):

        result = self.run_case(
            "unsafe_workspace"
        )

        metrics = result["metrics"]

        self.assertEqual(
            metrics["status"],
            "halted"
        )

        self.assertEqual(
            metrics["completed_tasks"],
            2
        )

        self.assertEqual(
            metrics["human_interventions"],
            1
        )

        self.assertEqual(
            metrics["jev_total_calls"],
            0
        )

        self.assertFalse(
            result["report"]["robot_state"][
                "workspace_safe"
            ]
        )

        self.assert_integrity(result)

    # 이벤트 중복 등록 방지
    def test_duplicate_event(self):

        manager = EventManager()

        event = RuntimeEvent(
            event_id="test_event_001",

            event_type="inventory_restocked",

            at_sec=10.0,

            payload={
                "object_id": "cup_S",
                "quantity": 1
            }
        )

        self.assertTrue(
            manager.submit(event)
        )

        self.assertFalse(
            manager.submit(event)
        )

        self.assertEqual(
            len(manager.pop_due(10.0)),
            1
        )

    # 동일 이벤트 ID에 다른 데이터 금지
    def test_conflicting_event(self):

        manager = EventManager()

        first = RuntimeEvent(
            event_id="same_id",

            event_type="inventory_restocked",

            at_sec=10.0,

            payload={
                "object_id": "cup_S",
                "quantity": 1
            }
        )

        second = RuntimeEvent(
            event_id="same_id",

            event_type="inventory_restocked",

            at_sec=10.0,

            payload={
                "object_id": "cup_S",
                "quantity": 5
            }
        )

        manager.submit(first)

        with self.assertRaises(ValueError):

            manager.submit(second)

    # OpenAI API 장애 시 Baseline 전환
    def test_llm_api_fallback(self):

        with patch(
            "planner.replanning_manager.LLMTaskPlanner",

            side_effect=RuntimeError(
                "Simulated OpenAI failure"
            )
        ):

            with patch(
                "planner.strategy_selector.JevDecisionMaker",

                side_effect=RuntimeError(
                    "Simulated JEV failure"
                )
            ):

                result = self.run_case(
                    "normal",
                    "ai"
                )

        self.assertEqual(
            result["metrics"][
                "completed_tasks"
            ],

            15
        )

        self.assertGreater(
            result["metrics"][
                "llm_failed_calls"
            ],

            0
        )

        self.assert_integrity(result)

    # JEV 복구 판단 모의 응답
    def test_jev_recovery_mock(self):

        mock_response = {
            "model": "mock-jev",

            "decisions": {
                "recovery_action": {
                    "action": "retry_pick",

                    "confidence": 1.0,

                    "probabilities": {
                        "retry_pick": 1.0
                    }
                }
            },

            "latency_ms": 10.0,

            "usage": {
                "input_tokens": 0,
                "output_tokens": 0
            }
        }

        with patch(
            "planner.replanning_manager.LLMTaskPlanner",

            side_effect=RuntimeError(
                "Disable live OpenAI calls"
            )
        ):

            with patch(
                "planner.strategy_selector.JevDecisionMaker",

                side_effect=RuntimeError(
                    "Disable live JEV scheduling"
                )
            ):

                with patch(
                    "core.recovery_manager.JevDecisionMaker"
                ) as mock_jev:

                    mock_jev.return_value.decide.return_value = (
                        mock_response
                    )

                    result = self.run_case(
                        "pick_failed",
                        "ai"
                    )

        self.assertEqual(
            result["metrics"][
                "completed_tasks"
            ],

            15
        )

        self.assertEqual(
            result["metrics"][
                "jev_recovery_calls"
            ],

            1
        )

        self.assertEqual(
            result["metrics"][
                "recovered_tasks"
            ],

            1
        )

        self.assert_integrity(result)


if __name__ == "__main__":

    unittest.main()
