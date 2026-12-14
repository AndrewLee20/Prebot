
from core.constraint_filter import ConstraintFilter
from planner.cost_calculator import CostCalculator
from planner.jev_decision import JevDecisionMaker


class StrategySelector:

    METRIC_KEYS = (
        "total_completion_sec",
        "average_customer_wait_sec",
        "max_customer_wait_sec"
    )

    def __init__(self, calculator=None):

        self.calculator = (
            calculator
            if calculator is not None
            else CostCalculator()
        )

        self.constraint_filter = ConstraintFilter()

    def dominates(self, metrics_a, metrics_b):

        # A가 모든 평가 지표에서 B 이상인지 확인
        no_worse = all(
            metrics_a[key] <= metrics_b[key]
            for key in self.METRIC_KEYS
        )

        # 적어도 하나의 지표에서는 더 우수해야 함
        strictly_better = any(
            metrics_a[key] < metrics_b[key]
            for key in self.METRIC_KEYS
        )

        return no_worse and strictly_better

    def pareto_filter(self, candidates):

        remaining = {}
        excluded = {}

        for candidate_id, candidate in candidates.items():

            dominated_by = None

            for other_id, other in candidates.items():

                if candidate_id == other_id:
                    continue

                if self.dominates(
                    other["metrics"],
                    candidate["metrics"]
                ):

                    dominated_by = other_id
                    break

            if dominated_by is not None:

                excluded[candidate_id] = (
                    f"Dominated by {dominated_by}"
                )

            else:
                remaining[candidate_id] = candidate

        return remaining, excluded

    def fallback_select(self, candidates):

        # 공정성을 우선하는 규칙 기반 대체 전략
        return min(
            candidates,
            key=lambda candidate_id: (
                candidates[candidate_id]["metrics"][
                    "max_customer_wait_sec"
                ],

                candidates[candidate_id]["metrics"][
                    "average_customer_wait_sec"
                ],

                candidates[candidate_id]["metrics"][
                    "total_completion_sec"
                ],

                candidate_id
            )
        )

    def build_jev_state(self, candidates):

        state = {
            "system": "Prebot",

            "decision_type":
                "order_scheduling_strategy_selection",

            "scheduling_policy":
                "Balance customer fairness and efficiency.",

            "metric_unit": "seconds",

            "candidates": {}
        }

        for candidate_id, candidate in candidates.items():

            order_sequence = list(
                dict.fromkeys(
                    task.order_id
                    for task in candidate["tasks"]
                )
            )

            metrics = candidate["metrics"]

            state["candidates"][candidate_id] = {
                "order_sequence": order_sequence,

                "sources": candidate["sources"],

                "total_completion_sec":
                    metrics["total_completion_sec"],

                "average_customer_wait_sec":
                    metrics["average_customer_wait_sec"],

                "max_customer_wait_sec":
                    metrics["max_customer_wait_sec"],

                "item_switches":
                    metrics["item_switches"],

                "tray_switches":
                    metrics["tray_switches"]
            }

        return state

    def build_jev_questions(self, candidates):

        criteria = {}

        for candidate_id, candidate in candidates.items():

            metrics = candidate["metrics"]

            criteria[candidate_id] = (
                f"Select {candidate_id}: "
                f"total completion time "
                f"{metrics['total_completion_sec']} sec, "
                f"average customer wait "
                f"{metrics['average_customer_wait_sec']} sec, "
                f"maximum customer wait "
                f"{metrics['max_customer_wait_sec']} sec."
            )

        return {
            "selected_strategy": {
                "type": "choice",

                "instructions": """
Select the most appropriate scheduling
candidate for Prebot.

All provided candidates have passed
task integrity validation.

The candidates represent different trade-offs
between efficiency and customer fairness.

Decision priorities:
1. Avoid excessive maximum customer waiting time.
2. Reduce average customer waiting time.
3. Reduce overall robot completion time.
4. Avoid sacrificing customer fairness for
   insignificant improvements in robot time.

Consider all three metrics together.

Do not invent inventory, deadlines,
robot failures, or other missing information.

Select exactly one candidate from
the provided choices.

Do not generate a new task sequence.
""",

                "criteria": criteria
            }
        }

    def select(
        self,
        candidates,
        original_tasks,
        initial_waiting_times
    ):

        # 1. 제약 조건 검증 및 중복 제거
        filtered = (
            self.constraint_filter.filter_candidates(
                candidates,
                original_tasks
            )
        )

        valid_candidates = filtered[
            "valid_candidates"
        ]

        rejected_candidates = filtered[
            "rejected_candidates"
        ]

        result = {
            "input_candidate_count": len(candidates),

            "unique_candidate_count":
                len(valid_candidates),

            "rejected_candidates":
                rejected_candidates,

            "dominated_candidates": {},

            "eligible_candidate_count": 0,

            "eligible_candidates": {},

            "selected_candidate": None,

            "selected_sources": [],

            "selection_method": None,

            "selected_metrics": None,

            "jev_called": False,

            "jev_result": None,

            "error_type": None,

            "execution_authorized": False
        }

        # 2. 유효한 후보가 없는 경우
        if not valid_candidates:

            result["selection_method"] = "hold"

            return result

        # 3. 모든 후보의 비용 재계산
        for candidate in valid_candidates.values():

            candidate["metrics"] = (
                self.calculator.evaluate(
                    candidate["tasks"],
                    initial_waiting_times
                )
            )

        # 4. Pareto Dominance 기반 필터링
        eligible, excluded = self.pareto_filter(
            valid_candidates
        )

        result["dominated_candidates"] = excluded

        result["eligible_candidate_count"] = len(
            eligible
        )

        result["eligible_candidates"] = {
            candidate_id: {
                "sources": candidate["sources"],
                "metrics": candidate["metrics"]
            }
            for candidate_id, candidate
            in eligible.items()
        }

        # 5. 유효한 최종 후보가 하나인 경우
        if len(eligible) == 1:

            selected_id = next(iter(eligible))

            result["selection_method"] = (
                "single_candidate"
            )

        # 6. 여러 후보가 존재하면 JEV 호출
        else:

            try:

                jev = JevDecisionMaker()

                state = self.build_jev_state(
                    eligible
                )

                questions = self.build_jev_questions(
                    eligible
                )

                result["jev_called"] = True

                jev_result = jev.decide(
                    state,
                    questions
                )

                result["jev_result"] = jev_result

                decision = jev_result["decisions"][
                    "selected_strategy"
                ]

                selected_id = decision["action"]

                # JEV가 반환한 후보 ID 검증
                if selected_id not in eligible:

                    raise ValueError(
                        "JEV selected an invalid candidate."
                    )

                result["selection_method"] = "jev"

            except Exception as error:

                # JEV 실패 시 규칙 기반 선택
                selected_id = self.fallback_select(
                    eligible
                )

                result["selection_method"] = "fallback"

                result["error_type"] = (
                    type(error).__name__
                )

        # 7. 최종 선택 결과 기록
        selected = eligible[selected_id]

        result["selected_candidate"] = selected_id

        result["selected_sources"] = (
            selected["sources"]
        )

        result["selected_metrics"] = (
            selected["metrics"]
        )

        return result
