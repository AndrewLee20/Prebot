
import time

from planner.oracle_planner import OraclePlanner
from planner.baseline_planner import BaselinePlanner
from planner.llm_planner import LLMTaskPlanner
from planner.strategy_selector import StrategySelector
from planner.transition_cost_calculator import (
    TransitionAwareCostCalculator
)

from core.constraint_filter import ConstraintFilter

from evaluation.scenarios import build_scenario

from run_oracle_benchmark import build_snapshot


class AblationRunner:

    WEIGHTS = {
        "average_customer_wait_sec": 0.4,
        "max_customer_wait_sec": 0.4,
        "total_completion_sec": 0.2
    }

    STRATEGIES = (
        "fifo",
        "sjf",
        "hybrid_v2",
        "llm_only",
        "exact_jev",
        "exact_rule"
    )

    def __init__(self):

        self.calculator = (
            TransitionAwareCostCalculator()
        )

        self.oracle = OraclePlanner(
            self.calculator
        )

        self.baseline = BaselinePlanner(
            self.calculator
        )

        self.selector = StrategySelector(
            self.calculator
        )

        self.constraint_filter = (
            ConstraintFilter()
        )

    # ==========================================
    # 1. 공통 후보 데이터 형식
    # ==========================================

    @staticmethod
    def make_candidate(name, tasks):

        return {
            "name": name,
            "reason": name,
            "order_sequence": list(
                dict.fromkeys(
                    task.order_id
                    for task in tasks
                )
            ),
            "tasks": list(tasks)
        }

    # ==========================================
    # 2. 정규화된 수치 기반 목적함수
    # ==========================================

    @classmethod
    def objective_score(cls, metrics, ideal):

        score = 0.0

        for key, weight in cls.WEIGHTS.items():

            optimum = ideal[key]

            if optimum <= 0:

                raise ValueError(
                    f"Invalid ideal metric: {key}"
                )

            gap = (
                (metrics[key] - optimum)
                / optimum
                * 100
            )

            score += weight * gap

        return score

    # ==========================================
    # 3. 후보 검증 및 중복 제거
    # ==========================================

    def analyze_candidates(
        self,
        candidates,
        original_tasks,
        waiting_times
    ):

        evaluated = []
        rejected = {}
        signatures = set()

        for name, candidate in candidates.items():

            plan = candidate["tasks"]

            valid, reason = (
                self.constraint_filter.validate_plan(
                    plan,
                    original_tasks
                )
            )

            if not valid:

                rejected[name] = reason

                continue

            signature = tuple(
                task.task_id
                for task in plan
            )

            if signature in signatures:

                continue

            signatures.add(signature)

            metrics = self.calculator.evaluate(
                plan,
                waiting_times
            )

            evaluated.append({

                "candidate_id": name,

                "order_sequence":
                    self.oracle.get_order_sequence(
                        plan
                    ),

                "metrics": metrics
            })

        if not evaluated:

            raise RuntimeError(
                "No feasible ablation candidates."
            )

        frontier = (
            self.oracle.get_pareto_frontier(
                evaluated
            )
        )

        return {
            "input_count": len(candidates),
            "unique_count": len(evaluated),
            "pareto_count": len(frontier),
            "rejected": rejected,
            "evaluated": evaluated,
            "frontier": frontier
        }

    # ==========================================
    # 4. 수치 기반 최종 선택
    # ==========================================

    def select_numerically(
        self,
        candidates,
        original_tasks,
        waiting_times,
        ideal
    ):

        analysis = self.analyze_candidates(
            candidates,
            original_tasks,
            waiting_times
        )

        winner = min(

            analysis["frontier"],

            key=lambda candidate: (

                self.objective_score(
                    candidate["metrics"],
                    ideal
                ),

                candidate["metrics"][
                    "max_customer_wait_sec"
                ],

                candidate["metrics"][
                    "average_customer_wait_sec"
                ],

                candidate["metrics"][
                    "total_completion_sec"
                ],

                candidate["candidate_id"]
            )
        )

        return {

            "selected_candidate":
                winner["candidate_id"],

            "selection_method":
                "weighted_numerical",

            "jev_called": False,

            "jev_result": None,

            "error_type": None,

            "candidate_analysis": analysis
        }

    # ==========================================
    # 5. GPT 후보군 생성
    # ==========================================

    def generate_llm_pool(
        self,
        orders,
        tasks,
        waiting_times,
        baseline_candidates
    ):

        started = time.perf_counter()

        planner = LLMTaskPlanner(
            self.calculator
        )

        response = planner.generate_candidates(

            orders=orders,

            tasks=tasks,

            initial_waiting_times=waiting_times
        )

        candidates = dict(
            baseline_candidates
        )

        for name, candidate in (
            response["candidates"].items()
        ):

            if name in candidates:

                raise ValueError(
                    "Duplicate candidate name."
                )

            candidates[name] = candidate

        elapsed_ms = (
            time.perf_counter() - started
        ) * 1000

        metadata = {

            "model": response.get("model"),

            "latency_ms":
                response.get("latency_ms", 0),

            "usage":
                response.get("usage", {}),

            "generated_candidate_count":
                len(response["candidates"])
        }

        return (
            candidates,
            elapsed_ms,
            metadata
        )

    # ==========================================
    # 6. Oracle 결과를 Exact 후보군으로 변환
    # ==========================================

    def generate_exact_pool(
        self,
        tasks,
        oracle_result
    ):

        lookup = {
            task.task_id: task
            for task in tasks
        }

        candidates = {}

        for candidate in (
            oracle_result["candidates"]
        ):

            name = candidate["candidate_id"]

            plan = [

                lookup[task_id]

                for task_id
                in candidate["task_ids"]
            ]

            candidates[name] = self.make_candidate(
                name,
                plan
            )

        return candidates

    # ==========================================
    # 7. 개별 전략의 계획 품질 평가
    # ==========================================

    def evaluate_strategy(
        self,
        strategy,
        candidates,
        selection,
        original_tasks,
        waiting_times,
        oracle_result,
        generation_ms,
        selection_ms,
        llm_metadata=None
    ):

        selected_name = selection[
            "selected_candidate"
        ]

        if selected_name not in candidates:

            raise RuntimeError(
                f"No valid selected plan: {strategy}"
            )

        plan = candidates[
            selected_name
        ]["tasks"]

        quality = self.oracle.evaluate_plan(

            plan=plan,

            original_tasks=original_tasks,

            oracle_result=oracle_result,

            initial_waiting_times=waiting_times
        )

        metrics = dict(
            quality["metrics"]
        )

        decision_ms = (
            generation_ms + selection_ms
        )

        decision_sec = decision_ms / 1000

        ideal = oracle_result[
            "ideal_metrics"
        ]

        # 최초 주문은 모두 실행 대기 중이므로
        # 계획 결정 시간만큼 완료 시각이 지연됨
        latency_adjusted = {

            key: metrics[key] + decision_sec

            for key in self.WEIGHTS
        }

        analysis = self.analyze_candidates(
            candidates,
            original_tasks,
            waiting_times
        )

        jev_result = (
            selection.get("jev_result")
            or {}
        )

        llm_usage = (
            (llm_metadata or {}).get("usage")
            or {}
        )

        jev_usage = (
            jev_result.get("usage")
            or {}
        )

        llm_tokens = (

            llm_usage.get("input_tokens", 0)

            + llm_usage.get("output_tokens", 0)
        )

        jev_tokens = (

            jev_usage.get("input_tokens", 0)

            + jev_usage.get("output_tokens", 0)
        )

        metrics.update({

            "objective_score":

                self.objective_score(
                    quality["metrics"],
                    ideal
                ),

            "latency_adjusted_score":

                self.objective_score(
                    latency_adjusted,
                    ideal
                ),

            "latency_adjusted_average_wait_sec":

                latency_adjusted[
                    "average_customer_wait_sec"
                ],

            "latency_adjusted_max_wait_sec":

                latency_adjusted[
                    "max_customer_wait_sec"
                ],

            "latency_adjusted_completion_sec":

                latency_adjusted[
                    "total_completion_sec"
                ],

            "generation_time_ms": generation_ms,

            "selection_time_ms": selection_ms,

            "decision_time_ms": decision_ms,

            "llm_calls":
                int(llm_metadata is not None),

            "jev_calls":
                int(
                    selection.get(
                        "jev_called", False
                    )
                ),

            "llm_tokens": llm_tokens,

            "jev_tokens": jev_tokens,

            "total_tokens":
                llm_tokens + jev_tokens,

            "llm_api_latency_ms":
                (llm_metadata or {}).get(
                    "latency_ms", 0
                ),

            "jev_api_latency_ms":
                jev_result.get(
                    "latency_ms", 0
                ),

            "is_pareto_optimal":
                int(
                    quality["is_pareto_optimal"]
                ),

            "dominating_candidate_count":
                quality[
                    "dominating_candidate_count"
                ],

            "input_candidate_count":
                analysis["input_count"],

            "unique_candidate_count":
                analysis["unique_count"],

            "pareto_candidate_count":
                analysis["pareto_count"],

            "rejected_candidate_count":
                len(analysis["rejected"])
        })

        # JEV의 API 오류 및 fallback 기록
        metrics["selection_error"] = int(

            selection.get("error_type")
            is not None
        )

        # 각 지표의 Oracle 대비 Gap
        for key, gap in (
            quality["optimality_gaps"].items()
        ):

            metrics[f"{key}_gap_percent"] = (
                gap["relative_gap_percent"]
            )

        return {

            "strategy": strategy,

            "order_sequence":
                quality["order_sequence"],

            "selection_method":
                selection["selection_method"],

            "selection_error_type":
                selection.get("error_type"),

            "metrics": metrics,

            "quality": quality,

            "candidate_analysis": analysis,

            "selection": selection,

            "llm_metadata": llm_metadata,

            "execution_authorized": False
        }

    # ==========================================
    # 8. 하나의 시나리오에서 6개 전략 평가
    # ==========================================

    def run_one(self, scenario_name):

        tasks, waiting_times = build_snapshot(
            scenario_name
        )

        if not tasks:

            raise ValueError(
                "No ready tasks."
            )

        scenario = build_scenario(
            scenario_name
        )

        ready_uids = {
            str(task.order_uid)
            for task in tasks
        }

        orders = [

            order

            for order in scenario["orders"]

            if str(order.orderUid) in ready_uids
        ]

        self.calculator.set_previous_task(None)

        # Oracle은 모든 전략의 공통 평가 기준
        oracle_started = time.perf_counter()

        oracle_result = self.oracle.search(
            tasks,
            waiting_times
        )

        oracle_ms = (
            time.perf_counter() - oracle_started
        ) * 1000

        ideal = oracle_result["ideal_metrics"]

        # --------------------------------------
        # FIFO / SJF
        # --------------------------------------

        results = []

        baseline_candidates = {}

        baseline_generation_ms = {}

        for strategy in ("fifo", "sjf"):

            started = time.perf_counter()

            plan = getattr(
                self.baseline,
                strategy
            )(tasks)

            candidate = self.make_candidate(
                strategy,
                plan
            )

            generation_ms = (
                time.perf_counter() - started
            ) * 1000

            baseline_candidates[strategy] = (
                candidate
            )

            baseline_generation_ms[strategy] = (
                generation_ms
            )

            evaluation = self.evaluate_strategy(

                strategy=strategy,

                candidates={
                    strategy: candidate
                },

                selection={
                    "selected_candidate": strategy,
                    "selection_method": strategy,
                    "jev_called": False
                },

                original_tasks=tasks,

                waiting_times=waiting_times,

                oracle_result=oracle_result,

                generation_ms=generation_ms,

                selection_ms=0.0
            )

            results.append(evaluation)

        # --------------------------------------
        # GPT 후보군: 한 번 생성하여 공유
        # --------------------------------------

        (
            llm_pool,
            llm_ms,
            llm_metadata
        ) = self.generate_llm_pool(

            orders,

            tasks,

            waiting_times,

            baseline_candidates
        )

        llm_generation_ms = (

            llm_ms

            + sum(
                baseline_generation_ms.values()
            )
        )

        # --------------------------------------
        # Exact 후보군: Oracle 탐색 결과 재사용
        # --------------------------------------

        started = time.perf_counter()

        exact_pool = self.generate_exact_pool(
            tasks,
            oracle_result
        )

        exact_generation_ms = (

            oracle_ms

            + (
                time.perf_counter() - started
            ) * 1000
        )

        # --------------------------------------
        # 동일한 후보군에 JEV / 수치 선택 적용
        # --------------------------------------

        configurations = [

            (
                "hybrid_v2",
                llm_pool,
                llm_generation_ms,
                llm_metadata,
                True
            ),

            (
                "llm_only",
                llm_pool,
                llm_generation_ms,
                llm_metadata,
                False
            ),

            (
                "exact_jev",
                exact_pool,
                exact_generation_ms,
                None,
                True
            ),

            (
                "exact_rule",
                exact_pool,
                exact_generation_ms,
                None,
                False
            )
        ]

        for (
            strategy,
            pool,
            generation_ms,
            metadata,
            use_jev
        ) in configurations:

            started = time.perf_counter()

            if use_jev:

                selection = self.selector.select(

                    candidates=pool,

                    original_tasks=tasks,

                    initial_waiting_times=(
                        waiting_times
                    )
                )

            else:

                selection = (
                    self.select_numerically(

                        candidates=pool,

                        original_tasks=tasks,

                        waiting_times=waiting_times,

                        ideal=ideal
                    )
                )

            selection_ms = (
                time.perf_counter() - started
            ) * 1000

            evaluation = self.evaluate_strategy(

                strategy=strategy,

                candidates=pool,

                selection=selection,

                original_tasks=tasks,

                waiting_times=waiting_times,

                oracle_result=oracle_result,

                generation_ms=generation_ms,

                selection_ms=selection_ms,

                llm_metadata=metadata
            )

            results.append(evaluation)

        # --------------------------------------
        # 실험 결과
        # --------------------------------------

        return {

            "scenario": scenario_name,

            "evaluation_scope":
                "initial_static_planning_snapshot",

            "weights":
                dict(self.WEIGHTS),

            "order_count":
                oracle_result["order_count"],

            "task_count":
                len(tasks),

            "oracle_reference_time_ms":
                oracle_ms,

            "ideal_metrics": ideal,

            "oracle_pareto_frontier":
                oracle_result["pareto_frontier"],

            "physical_llm_calls": 1,

            "reported_jev_calls": sum(

                result["metrics"]["jev_calls"]

                for result in results
            ),

            "shared_llm_candidate_pool": True,

            "shared_exact_candidate_pool": True,

            "results": results,

            "execution_authorized": False
        }
