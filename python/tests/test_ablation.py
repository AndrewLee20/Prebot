
import unittest

from unittest.mock import patch

from evaluation.ablation_runner import (
    AblationRunner
)

from run_oracle_benchmark import (
    build_snapshot,
    restore_plan
)


class TestAblation(unittest.TestCase):

    def setUp(self):

        self.runner = AblationRunner()

        self.tasks, self.waiting_times = (
            build_snapshot("long_first")
        )

        self.oracle_result = (
            self.runner.oracle.search(

                self.tasks,

                self.waiting_times
            )
        )

        self.ideal = self.oracle_result[
            "ideal_metrics"
        ]

    # ==========================================
    # 1. 목적함수 검증
    # ==========================================

    def test_objective_score(self):

        ideal = {

            "average_customer_wait_sec": 200,

            "max_customer_wait_sec": 300,

            "total_completion_sec": 100
        }

        metrics = {

            "average_customer_wait_sec": 220,

            "max_customer_wait_sec": 330,

            "total_completion_sec": 110
        }

        score = self.runner.objective_score(
            metrics,
            ideal
        )

        self.assertAlmostEqual(
            score,
            10.0
        )

        self.assertAlmostEqual(

            self.runner.objective_score(
                ideal,
                ideal
            ),

            0.0
        )

    # ==========================================
    # 2. Exact 후보 생성 검증
    # ==========================================

    def test_exact_candidate_pool(self):

        pool = self.runner.generate_exact_pool(

            self.tasks,

            self.oracle_result
        )

        self.assertEqual(
            len(pool),
            24
        )

        for candidate in pool.values():

            self.assertIn(
                "tasks",
                candidate
            )

            self.assertIn(
                "order_sequence",
                candidate
            )

            self.assertEqual(
                len(candidate["tasks"]),
                15
            )

    # ==========================================
    # 3. 수치 기반 선택의 최적성 검증
    # ==========================================

    def test_exact_rule_optimality(self):

        pool = self.runner.generate_exact_pool(

            self.tasks,

            self.oracle_result
        )

        selection = (
            self.runner.select_numerically(

                pool,

                self.tasks,

                self.waiting_times,

                self.ideal
            )
        )

        plan = pool[
            selection["selected_candidate"]
        ]["tasks"]

        quality = self.runner.oracle.evaluate_plan(

            plan,

            self.tasks,

            self.oracle_result,

            self.waiting_times
        )

        self.assertTrue(
            quality["is_pareto_optimal"]
        )

        selected_score = (
            self.runner.objective_score(

                quality["metrics"],

                self.ideal
            )
        )

        all_scores = [

            self.runner.objective_score(

                candidate["metrics"],

                self.ideal
            )

            for candidate
            in self.oracle_result["candidates"]
        ]

        self.assertAlmostEqual(

            selected_score,

            min(all_scores),

            places=8
        )

        self.assertEqual(
            quality["order_sequence"],
            [2, 1, 4, 3]
        )

        self.assertFalse(
            selection["jev_called"]
        )

    # ==========================================
    # 4. 후보 중복 제거 및 잘못된 후보 거부
    # ==========================================

    def test_candidate_validation(self):

        valid = self.runner.make_candidate(

            "valid",

            self.tasks
        )

        duplicate = self.runner.make_candidate(

            "duplicate",

            self.tasks
        )

        invalid = self.runner.make_candidate(

            "invalid",

            self.tasks[:-1]
        )

        candidates = {

            "valid": valid,

            "duplicate": duplicate,

            "invalid": invalid
        }

        analysis = self.runner.analyze_candidates(

            candidates,

            self.tasks,

            self.waiting_times
        )

        self.assertEqual(
            analysis["input_count"],
            3
        )

        self.assertEqual(
            analysis["unique_count"],
            1
        )

        self.assertIn(

            "invalid",

            analysis["rejected"]
        )

    # ==========================================
    # 5. AI 판단 지연 시간 반영
    # ==========================================

    def test_latency_adjusted_score(self):

        plan = restore_plan(

            self.tasks,

            [2, 1, 4, 3]
        )

        candidate = self.runner.make_candidate(

            "test_plan",

            plan
        )

        result = self.runner.evaluate_strategy(

            strategy="test",

            candidates={
                "test_plan": candidate
            },

            selection={
                "selected_candidate": "test_plan",
                "selection_method": "mock",
                "jev_called": False
            },

            original_tasks=self.tasks,

            waiting_times=self.waiting_times,

            oracle_result=self.oracle_result,

            generation_ms=2000.0,

            selection_ms=500.0
        )

        metrics = result["metrics"]

        self.assertEqual(
            metrics["decision_time_ms"],
            2500.0
        )

        self.assertEqual(
            metrics[
                "latency_adjusted_average_wait_sec"
            ],
            220.5
        )

        self.assertEqual(
            metrics[
                "latency_adjusted_max_wait_sec"
            ],
            344.5
        )

        self.assertEqual(
            metrics[
                "latency_adjusted_completion_sec"
            ],
            145.5
        )

        self.assertGreater(

            metrics["latency_adjusted_score"],

            metrics["objective_score"]
        )

    # ==========================================
    # 6. 전체 전략 및 후보 공유 검증
    # ==========================================

    def test_paired_ablation(self):

        def mock_generate(

            orders,

            tasks,

            initial_waiting_times
        ):

            plan = restore_plan(

                tasks,

                [1, 2, 4, 3]
            )

            return {

                "model": "mock",

                "latency_ms": 1000.0,

                "usage": {

                    "input_tokens": 100,

                    "output_tokens": 50,

                    "total_tokens": 150
                },

                "candidates": {

                    "llm_candidate_1":
                        self.runner.make_candidate(

                            "llm_candidate_1",

                            plan
                        )
                }
            }

        # JEV가 호출되는 경로만 대체한다.
        # 실제 수치 선택 및 평가 로직은 실행한다.
        def mock_jev_selection(

            candidates,

            original_tasks,

            initial_waiting_times
        ):

            selection = (
                self.runner.select_numerically(

                    candidates,

                    original_tasks,

                    initial_waiting_times,

                    self.ideal
                )
            )

            selection["selection_method"] = (
                "mock_jev"
            )

            selection["jev_called"] = True

            selection["jev_result"] = {

                "latency_ms": 300.0,

                "usage": {

                    "input_tokens": 80,

                    "output_tokens": 20
                }
            }

            return selection

        with patch(

            "evaluation.ablation_runner.LLMTaskPlanner"

        ) as mock_planner:

            mock_planner.return_value \
                .generate_candidates.side_effect = (
                    mock_generate
                )

            with patch.object(

                self.runner.selector,

                "select",

                side_effect=mock_jev_selection

            ) as mock_selector:

                trial = self.runner.run_one(
                    "long_first"
                )

        mock_planner.return_value \
            .generate_candidates.assert_called_once()

        self.assertEqual(
            mock_selector.call_count,
            2
        )

        self.assertEqual(
            len(trial["results"]),
            6
        )

        self.assertEqual(
            trial["physical_llm_calls"],
            1
        )

        results = {

            result["strategy"]: result

            for result in trial["results"]
        }

        self.assertEqual(

            set(results),

            set(AblationRunner.STRATEGIES)
        )

        # GPT 후보군과 생성 비용이 동일한지 확인
        hybrid = results["hybrid_v2"]

        llm_only = results["llm_only"]

        self.assertEqual(

            hybrid["candidate_analysis"],

            llm_only["candidate_analysis"]
        )

        self.assertEqual(

            hybrid["metrics"]["generation_time_ms"],

            llm_only["metrics"]["generation_time_ms"]
        )

        # Exact 후보군과 생성 비용 동일성 확인
        exact_jev = results["exact_jev"]

        exact_rule = results["exact_rule"]

        self.assertEqual(

            exact_jev["candidate_analysis"],

            exact_rule["candidate_analysis"]
        )

        self.assertEqual(

            exact_jev["metrics"]["generation_time_ms"],

            exact_rule["metrics"]["generation_time_ms"]
        )

        self.assertEqual(

            exact_rule["metrics"]["llm_calls"],

            0
        )

        self.assertEqual(

            exact_rule["metrics"]["jev_calls"],

            0
        )

        self.assertEqual(

            exact_rule["order_sequence"],

            [2, 1, 4, 3]
        )

        for result in results.values():

            self.assertFalse(
                result["execution_authorized"]
            )

            self.assertGreaterEqual(

                result["metrics"][
                    "latency_adjusted_score"
                ],

                result["metrics"][
                    "objective_score"
                ]
            )


if __name__ == "__main__":

    unittest.main()
