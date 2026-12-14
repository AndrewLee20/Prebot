
import unittest

from unittest.mock import patch

from planner.oracle_planner import (
    OraclePlanner
)

from planner.baseline_planner import (
    BaselinePlanner
)

from run_oracle_benchmark import (
    build_snapshot,
    restore_plan
)


class TestOraclePlanner(unittest.TestCase):

    def setUp(self):

        self.oracle = OraclePlanner()

    # ==========================================
    # 1. 전체 순열 탐색 검증
    # ==========================================

    def test_exhaustive_search(self):

        tasks, waiting_times = (
            build_snapshot("normal")
        )

        result = self.oracle.search(
            tasks,
            waiting_times
        )

        self.assertEqual(
            result["order_count"],
            4
        )

        self.assertEqual(
            result["task_count"],
            15
        )

        self.assertEqual(
            result["theoretical_candidate_count"],
            24
        )

        self.assertEqual(
            result["feasible_candidate_count"],
            24
        )

        self.assertEqual(
            result["rejected_candidate_count"],
            0
        )

        sequences = {

            tuple(
                candidate["order_sequence"]
            )

            for candidate
            in result["candidates"]
        }

        self.assertEqual(
            len(sequences),
            24
        )

        original_ids = {

            task.task_id

            for task in tasks
        }

        for candidate in result["candidates"]:

            self.assertEqual(

                set(candidate["task_ids"]),

                original_ids
            )

            self.assertEqual(
                len(candidate["task_ids"]),
                len(tasks)
            )

    # ==========================================
    # 2. Pareto Dominance 판정
    # ==========================================

    def test_dominance(self):

        first = {

            "average_customer_wait_sec": 200,

            "max_customer_wait_sec": 300,

            "total_completion_sec": 145
        }

        second = {

            "average_customer_wait_sec": 210,

            "max_customer_wait_sec": 310,

            "total_completion_sec": 145
        }

        tradeoff = {

            "average_customer_wait_sec": 190,

            "max_customer_wait_sec": 320,

            "total_completion_sec": 145
        }

        self.assertTrue(
            self.oracle.dominates(
                first, second
            )
        )

        self.assertFalse(
            self.oracle.dominates(
                second, first
            )
        )

        self.assertFalse(
            self.oracle.dominates(
                first, tradeoff
            )
        )

        self.assertFalse(
            self.oracle.dominates(
                first, first
            )
        )

    # ==========================================
    # 3. Pareto Frontier 무결성
    # ==========================================

    def test_pareto_frontier(self):

        tasks, waiting_times = (
            build_snapshot("long_first")
        )

        result = self.oracle.search(
            tasks,
            waiting_times
        )

        frontier = result["pareto_frontier"]

        self.assertGreaterEqual(
            len(frontier),
            1
        )

        for candidate in frontier:

            self.assertFalse(

                any(

                    self.oracle.dominates(

                        other["metrics"],

                        candidate["metrics"]
                    )

                    for other
                    in result["candidates"]
                )
            )

        # Frontier에서 제외된 모든 후보는
        # 다른 계획에 의해 지배되어야 함
        frontier_ids = {

            candidate["candidate_id"]

            for candidate in frontier
        }

        for candidate in result["candidates"]:

            if (
                candidate["candidate_id"]
                in frontier_ids
            ):

                continue

            self.assertTrue(

                any(

                    self.oracle.dominates(

                        other["metrics"],

                        candidate["metrics"]
                    )

                    for other in frontier
                )
            )

    # ==========================================
    # 4. 기존 Baseline과 비용 모델 일치
    # ==========================================

    def test_baseline_metrics(self):

        tasks, waiting_times = (
            build_snapshot("long_first")
        )

        result = self.oracle.search(
            tasks,
            waiting_times
        )

        baseline = BaselinePlanner(
            self.oracle.calculator
        )

        plans = baseline.generate_candidates(
            tasks
        )

        fifo = self.oracle.evaluate_plan(

            plans["fifo"],

            tasks,

            result,

            waiting_times
        )

        sjf = self.oracle.evaluate_plan(

            plans["sjf"],

            tasks,

            result,

            waiting_times
        )

        self.assertEqual(
            fifo["metrics"][
                "average_customer_wait_sec"
            ],
            256.0
        )

        self.assertEqual(
            fifo["metrics"][
                "max_customer_wait_sec"
            ],
            322.0
        )

        self.assertEqual(
            sjf["metrics"][
                "average_customer_wait_sec"
            ],
            208.0
        )

        self.assertEqual(
            sjf["metrics"][
                "max_customer_wait_sec"
            ],
            385.0
        )

    # ==========================================
    # 5. AI 기존 계획 평가
    # ==========================================

    def test_saved_ai_plan(self):

        tasks, waiting_times = (
            build_snapshot("long_first")
        )

        result = self.oracle.search(
            tasks,
            waiting_times
        )

        plan = restore_plan(
            tasks,
            [1, 2, 4, 3]
        )

        evaluation = self.oracle.evaluate_plan(

            plan,

            tasks,

            result,

            waiting_times
        )

        self.assertEqual(
            evaluation["metrics"][
                "average_customer_wait_sec"
            ],
            219.0
        )

        self.assertEqual(
            evaluation["metrics"][
                "max_customer_wait_sec"
            ],
            344.0
        )

        self.assertEqual(
            evaluation["metrics"][
                "total_completion_sec"
            ],
            145.0
        )

        for gap in (
            evaluation["optimality_gaps"].values()
        ):

            self.assertGreaterEqual(
                gap["absolute_gap"],
                -1e-9
            )

    # ==========================================
    # 6. 잘못된 주문 순서 거부
    # ==========================================

    def test_invalid_plan(self):

        tasks, _ = build_snapshot(
            "normal"
        )

        with self.assertRaises(ValueError):

            restore_plan(
                tasks,
                [1, 1, 2, 3]
            )

    # ==========================================
    # 7. 탐색 공간 제한
    # ==========================================

    def test_search_limit(self):

        tasks, waiting_times = (
            build_snapshot("normal")
        )

        with patch.object(

            OraclePlanner,

            "MAX_ORDERS",

            3
        ):

            with self.assertRaises(ValueError):

                self.oracle.search(
                    tasks,
                    waiting_times
                )

    # ==========================================
    # 8. 단일 주문 최적 계획
    # ==========================================

    def test_single_order(self):

        tasks, waiting_times = (
            build_snapshot("normal")
        )

        single_order_tasks = [

            task

            for task in tasks

            if task.order_id == 4
        ]

        result = self.oracle.search(

            single_order_tasks,

            waiting_times
        )

        self.assertEqual(
            result["feasible_candidate_count"],
            1
        )

        self.assertEqual(
            result["pareto_candidate_count"],
            1
        )

        evaluation = self.oracle.evaluate_plan(

            single_order_tasks,

            single_order_tasks,

            result,

            waiting_times
        )

        self.assertTrue(
            evaluation["is_pareto_optimal"]
        )

        for gap in (
            evaluation["optimality_gaps"].values()
        ):

            self.assertEqual(
                gap["absolute_gap"],
                0.0
            )


if __name__ == "__main__":

    unittest.main()
