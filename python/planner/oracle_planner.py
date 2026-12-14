
import math
import time

from itertools import permutations

from core.constraint_filter import (
    ConstraintFilter
)

from planner.transition_cost_calculator import (
    TransitionAwareCostCalculator
)


class OraclePlanner:

    OBJECTIVES = (
        "average_customer_wait_sec",
        "max_customer_wait_sec",
        "total_completion_sec"
    )

    MAX_ORDERS = 7

    EPSILON = 1e-9

    def __init__(self, calculator=None):

        self.calculator = (
            calculator
            or TransitionAwareCostCalculator()
        )

        self.constraint_filter = (
            ConstraintFilter()
        )

    # ==========================================
    # 1. 주문별 작업 그룹 생성
    # ==========================================

    @staticmethod
    def group_tasks(tasks):

        groups = {}

        for task in tasks:

            uid = str(task.order_uid)

            groups.setdefault(
                uid, []
            ).append(task)

        return groups

    # ==========================================
    # 2. 계획의 주문 순서 추출
    # ==========================================

    @staticmethod
    def get_order_sequence(tasks):

        return list(
            dict.fromkeys(
                task.order_id
                for task in tasks
            )
        )

    # ==========================================
    # 3. Pareto Dominance 판정
    # ==========================================

    @classmethod
    def dominates(cls, first, second):

        no_worse = all(

            first[key]
            <= second[key] + cls.EPSILON

            for key in cls.OBJECTIVES
        )

        strictly_better = any(

            first[key]
            < second[key] - cls.EPSILON

            for key in cls.OBJECTIVES
        )

        return (
            no_worse
            and strictly_better
        )

    # ==========================================
    # 4. Pareto Frontier 생성
    # ==========================================

    def get_pareto_frontier(
        self,
        candidates
    ):

        frontier = []

        for candidate in candidates:

            metrics = candidate["metrics"]

            if any(

                self.dominates(
                    existing["metrics"],
                    metrics
                )

                for existing in frontier
            ):

                continue

            frontier = [

                existing

                for existing in frontier

                if not self.dominates(
                    metrics,
                    existing["metrics"]
                )
            ]

            frontier.append(candidate)

        return frontier

    # ==========================================
    # 5. 가능한 전체 주문 순서 탐색
    # ==========================================

    def search(
        self,
        tasks,
        initial_waiting_times=None,
        previous_task=None
    ):

        start_time = time.perf_counter()

        if not tasks:

            raise ValueError(
                "Oracle requires at least one task."
            )

        valid, reason = (
            self.constraint_filter.validate_plan(
                tasks,
                tasks
            )
        )

        if not valid:

            raise ValueError(reason)

        groups = self.group_tasks(tasks)

        order_count = len(groups)

        if order_count > self.MAX_ORDERS:

            raise ValueError(
                f"Oracle supports at most "
                f"{self.MAX_ORDERS} orders."
            )

        waiting_times = (
            initial_waiting_times or {}
        )

        self.calculator.set_previous_task(
            previous_task
        )

        candidates = []

        rejected_count = 0

        for index, sequence in enumerate(

            permutations(groups.keys()),

            start=1
        ):

            plan = [

                task

                for uid in sequence

                for task in groups[uid]
            ]

            valid, _ = (
                self.constraint_filter.validate_plan(
                    plan,
                    tasks
                )
            )

            if not valid:

                rejected_count += 1

                continue

            metrics = self.calculator.evaluate(
                plan,
                waiting_times
            )

            candidates.append({

                "candidate_id":
                    f"oracle_{index:05d}",

                "order_sequence":
                    self.get_order_sequence(plan),

                "order_uid_sequence":
                    list(sequence),

                "task_ids": [
                    task.task_id
                    for task in plan
                ],

                "metrics": metrics
            })

        if not candidates:

            raise RuntimeError(
                "No feasible Oracle plan."
            )

        # ======================================
        # 6. 각 목표의 최솟값 계산
        # ======================================

        ideal_metrics = {

            key: min(

                candidate["metrics"][key]

                for candidate in candidates
            )

            for key in self.OBJECTIVES
        }

        objective_optima = {}

        for key in self.OBJECTIVES:

            objective_optima[key] = [

                candidate

                for candidate in candidates

                if abs(

                    candidate["metrics"][key]
                    - ideal_metrics[key]

                ) <= self.EPSILON
            ]

        # ======================================
        # 7. Pareto Frontier 계산
        # ======================================

        frontier = self.get_pareto_frontier(
            candidates
        )

        return {

            "status": "completed",

            "order_count": order_count,

            "task_count": len(tasks),

            "theoretical_candidate_count":
                math.factorial(order_count),

            "feasible_candidate_count":
                len(candidates),

            "rejected_candidate_count":
                rejected_count,

            "pareto_candidate_count":
                len(frontier),

            "ideal_metrics":
                ideal_metrics,

            "objective_optima":
                objective_optima,

            "pareto_frontier":
                frontier,

            "candidates":
                candidates,

            "search_latency_ms": round(

                (
                    time.perf_counter()
                    - start_time
                ) * 1000,

                3
            ),

            "execution_authorized": False
        }

    # ==========================================
    # 8. 개별 계획의 Oracle 대비 성능 평가
    # ==========================================

    def evaluate_plan(
        self,
        plan,
        original_tasks,
        oracle_result,
        initial_waiting_times=None,
        previous_task=None
    ):

        valid, reason = (
            self.constraint_filter.validate_plan(
                plan,
                original_tasks
            )
        )

        if not valid:

            raise ValueError(reason)

        self.calculator.set_previous_task(
            previous_task
        )

        metrics = self.calculator.evaluate(

            plan,

            initial_waiting_times or {}
        )

        task_ids = [

            task.task_id

            for task in plan
        ]

        matches = [

            candidate

            for candidate
            in oracle_result["candidates"]

            if candidate["task_ids"] == task_ids
        ]

        if len(matches) != 1:

            raise ValueError(
                "Plan is outside Oracle search space."
            )

        matched = matches[0]

        # 다른 평가 조건으로 생성한 Oracle과
        # 비교하는 실수 방지
        if metrics != matched["metrics"]:

            raise ValueError(
                "Oracle evaluation context mismatch."
            )

        gaps = {}

        for key in self.OBJECTIVES:

            optimum = (
                oracle_result["ideal_metrics"][key]
            )

            actual = metrics[key]

            absolute_gap = (
                actual - optimum
            )

            relative_gap = (

                absolute_gap / optimum * 100

                if optimum > self.EPSILON

                else None
            )

            gaps[key] = {

                "actual": actual,

                "optimal": optimum,

                "absolute_gap": round(
                    absolute_gap, 4
                ),

                "relative_gap_percent": round(
                    relative_gap, 4
                ) if relative_gap is not None else None
            }

        dominating_candidates = [

            candidate["order_sequence"]

            for candidate
            in oracle_result["candidates"]

            if self.dominates(

                candidate["metrics"],

                metrics
            )
        ]

        return {

            "order_sequence":
                self.get_order_sequence(plan),

            "metrics":
                metrics,

            "optimality_gaps":
                gaps,

            "is_pareto_optimal":
                not dominating_candidates,

            "dominating_candidate_count":
                len(dominating_candidates),

            "dominating_order_sequences":
                dominating_candidates
        }
