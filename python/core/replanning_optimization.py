
from core.constraint_filter import ConstraintFilter

from planner.baseline_planner import BaselinePlanner

from planner.transition_cost_calculator import (
    TransitionAwareCostCalculator
)

from planner.optimized_replanning_manager import (
    OptimizedReplanningManager
)


class ReplanningOptimizationMixin:

    def __init__(self, *args, **kwargs):

        super().__init__(*args, **kwargs)

        self.cached_tasks = []

        self.cache_hits = 0

        self.fresh_planning_rounds = 0

        self.cache_invalidations = []

        self.optimization_filter = ConstraintFilter()

        if self.strategy == "ai":

            self.calculator = (
                TransitionAwareCostCalculator()
            )

            self.baseline = BaselinePlanner(
                self.calculator
            )

            self.replanner = (
                OptimizedReplanningManager(
                    self.calculator
                )
            )

    # ==========================================
    # 1. 계획 무효화
    # ==========================================

    def invalidate_cached_plan(self, reason):

        if not self.cached_tasks:

            return

        record = {
            "elapsed_sec": self.elapsed_sec,

            "reason": reason,

            "remaining_order_ids": list(
                dict.fromkeys(
                    task.order_id
                    for task in self.cached_tasks
                )
            )
        }

        self.cache_invalidations.append(record)

        self.cached_tasks = []

        self.log(
            "cached_plan_invalidated",
            record
        )

    # ==========================================
    # 2. 외부 이벤트 감지
    # ==========================================

    def process_events(self):

        history_size = len(
            self.event_manager.history
        )

        success = super().process_events()

        if self.strategy != "ai":

            return success

        new_events = self.event_manager.history[
            history_size:
        ]

        for event in new_events:

            if event["status"] != "applied":

                continue

            event_type = event["event_type"]

            if event_type in (
                "order_received",
                "inventory_restocked"
            ):

                self.invalidate_cached_plan(
                    event_type
                )

        if not success:

            self.invalidate_cached_plan(
                "event_processing_failed"
            )

        return success

    # ==========================================
    # 3. 작업 내용 비교
    # ==========================================

    @staticmethod
    def task_signature(task):

        data = task.model_dump(mode="json")

        # 트레이 배정은 별도로 검증
        data.pop("target", None)

        return data

    # ==========================================
    # 4. 기존 계획 재사용 가능 여부
    # ==========================================

    def validate_cached_plan(self, ready_tasks):

        if not self.cached_tasks:

            return None, "empty_cache"

        can_schedule, reason = (
            self.robot_manager.can_schedule()
        )

        if not can_schedule:

            return None, reason

        current_tasks = {
            task.task_id: task
            for task in ready_tasks
        }

        cached_tasks = {
            task.task_id: task
            for task in self.cached_tasks
        }

        if (
            len(current_tasks) != len(ready_tasks)
            or len(cached_tasks) != len(self.cached_tasks)
        ):

            return None, "duplicate_task_ids"

        # 현재 실행 가능한 작업 목록 변화 확인
        if set(current_tasks) != set(cached_tasks):

            return None, "ready_task_set_changed"

        # 작업의 상태, 내용, 재시도 횟수 확인
        for task_id, old_task in cached_tasks.items():

            new_task = current_tasks[task_id]

            if (
                self.task_signature(old_task)
                != self.task_signature(new_task)
            ):

                return None, "task_state_changed"

        # 기존 실행 순서는 유지하면서
        # 최신 트레이 배정 적용
        updated_plan = [

            current_tasks[task.task_id]

            for task in self.cached_tasks
        ]

        valid, reason = (
            self.optimization_filter.validate_plan(
                updated_plan,
                ready_tasks
            )
        )

        if not valid:

            return None, reason

        self.calculator.set_previous_task(
            self.previous_task
        )

        # 트레이 재배정 전후 예상 비용 비교
        old_metrics = self.calculator.evaluate(
            self.cached_tasks
        )

        new_metrics = self.calculator.evaluate(
            updated_plan
        )

        # 트레이 ID가 바뀌어도 실행 비용과
        # 주문별 완료 시각이 동일하면 재사용
        for key in (
            "total_completion_sec",
            "order_completion_times",
            "item_switches",
            "tray_switches",
            "initial_transition_sec"
        ):

            if old_metrics[key] != new_metrics[key]:

                return None, "transition_cost_changed"

        return updated_plan, "valid_cached_plan"

    # ==========================================
    # 5. 실행할 주문 선택
    # ==========================================

    def choose_next_order(self, ready_tasks):

        # FIFO/SJF는 기존 방식 유지
        if self.strategy != "ai":

            return super().choose_next_order(
                ready_tasks
            )

        if not ready_tasks:

            self.invalidate_cached_plan(
                "no_ready_tasks"
            )

            return None

        self.calculator.set_previous_task(
            self.previous_task
        )

        cached_plan, reason = (
            self.validate_cached_plan(
                ready_tasks
            )
        )

        # --------------------------------------
        # 기존 계획 재사용
        # --------------------------------------

        if cached_plan is not None:

            self.cache_hits += 1

            first_task = cached_plan[0]

            selected_uid = str(
                first_task.order_uid
            )

            selected_tray = first_task.target

            sequence = list(
                dict.fromkeys(
                    task.order_id
                    for task in cached_plan
                )
            )

            waiting_times = {
                str(task.order_uid): (
                    self.elapsed_sec
                    - self.arrival_times[
                        str(task.order_uid)
                    ]
                )

                for task in cached_plan
            }

            metrics = self.calculator.evaluate(
                cached_plan,
                waiting_times
            )

            self.planning_history.append({
                "elapsed_sec": self.elapsed_sec,

                "ready_orders": len(sequence),

                "selected_order_id":
                    first_task.order_id,

                "planned_order_sequence":
                    sequence,

                "method": "cached_plan",

                "llm_status": "skipped",

                "llm_metadata": None,

                "selection": None,

                "generation_method":
                    "cached_plan",

                "predicted_metrics": metrics,

                "latency_ms": 0.0
            })

            self.cached_tasks = [
                task.model_copy(deep=True)

                for task in cached_plan

                if str(task.order_uid)
                != selected_uid
            ]

            self.log(
                "cached_plan_reused",
                {
                    "order_id":
                        first_task.order_id,

                    "remaining_sequence":
                        sequence,

                    "cache_hits":
                        self.cache_hits
                }
            )

            return selected_uid, selected_tray

        # --------------------------------------
        # 새로운 계획 수립
        # --------------------------------------

        self.invalidate_cached_plan(reason)

        self.fresh_planning_rounds += 1

        selected = super().choose_next_order(
            ready_tasks
        )

        if selected is None:

            return None

        selected_uid, selected_tray = selected

        planning = self.planning_history[-1]

        sequence = planning[
            "planned_order_sequence"
        ]

        groups = {}

        for task in ready_tasks:

            groups.setdefault(
                task.order_id,
                []
            ).append(task)

        # 선택된 전체 계획 복원
        planned_tasks = [
            task

            for order_id in sequence

            for task in groups[order_id]
        ]

        valid, reason = (
            self.optimization_filter.validate_plan(
                planned_tasks,
                ready_tasks
            )
        )

        if not valid:

            raise RuntimeError(
                f"Invalid selected plan: {reason}"
            )

        if str(
            planned_tasks[0].order_uid
        ) != selected_uid:

            raise RuntimeError(
                "Selected order mismatch."
            )

        # 이번에 실행할 주문을 제외한
        # 나머지 주문 계획 저장
        self.cached_tasks = [

            task.model_copy(deep=True)

            for task in planned_tasks

            if str(task.order_uid)
            != selected_uid
        ]

        planning["generation_method"] = (
            "exact_small_search"

            if len(sequence) <= 2

            else "llm_and_baselines"
        )

        self.log(
            "new_plan_cached",
            {
                "selected_order_id":
                    planned_tasks[0].order_id,

                "remaining_sequence": list(
                    dict.fromkeys(
                        task.order_id
                        for task in self.cached_tasks
                    )
                ),

                "generation_method":
                    planning["generation_method"]
            }
        )

        return selected_uid, selected_tray

    # ==========================================
    # 6. 실행 중 실패 감지
    # ==========================================

    def execute_order(self, order_uid, tray_id):

        history_size = len(
            self.execution_history
        )

        success = super().execute_order(
            order_uid,
            tray_id
        )

        if self.strategy != "ai":

            return success

        new_executions = (
            self.execution_history[history_size:]
        )

        failure_count = sum(

            execution["report"]["summary"].get(
                "failure_events",
                0
            )

            for execution in new_executions
        )

        # 복구에 성공했더라도 실패가 발생했다면
        # 기존 계획의 비용 가정이 달라질 수 있음
        if failure_count > 0:

            self.invalidate_cached_plan(
                "execution_failure"
            )

        elif not success:

            self.invalidate_cached_plan(
                "execution_interrupted"
            )

        elif (
            self.get_order_status(order_uid)
            != "completed"
        ):

            self.invalidate_cached_plan(
                "order_not_completed"
            )

        return success

    # ==========================================
    # 7. 최적화 결과 기록
    # ==========================================

    def get_report(self):

        report = super().get_report()

        total_decisions = (
            self.cache_hits
            + self.fresh_planning_rounds
        )

        report["runtime_version"] = (
            "optimized_v2"
        )

        report["summary"].update({

            "plan_cache_hits":
                self.cache_hits,

            "fresh_planning_rounds":
                self.fresh_planning_rounds,

            "plan_cache_invalidations":
                len(self.cache_invalidations),

            "plan_cache_hit_rate": round(

                self.cache_hits
                / total_decisions,

                4

            ) if total_decisions > 0 else None
        })

        report["cache_invalidation_history"] = (
            self.cache_invalidations
        )

        return report
