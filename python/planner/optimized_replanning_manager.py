
import time

from itertools import permutations

from planner.replanning_manager import (
    ReplanningManager
)


class OptimizedReplanningManager(ReplanningManager):

    def replan(
        self,
        orders,
        remaining_tasks,
        initial_waiting_times,
        elapsed_sec
    ):

        groups = self.baseline.group_by_order(
            remaining_tasks
        )

        order_count = len(groups)

        # ==========================================
        # 1. 주문 3개 이상: 기존 LLM 기반 재계획
        # ==========================================

        if order_count > 2:

            result = super().replan(
                orders=orders,
                remaining_tasks=remaining_tasks,
                initial_waiting_times=(
                    initial_waiting_times
                ),
                elapsed_sec=elapsed_sec
            )

            result["generation_method"] = (
                "llm_and_baselines"
            )

            return result

        # ==========================================
        # 2. 주문 1~2개: Exact Small Search
        # ==========================================

        start_time = time.perf_counter()

        result = {
            "status": "no_remaining_tasks",
            "remaining_tasks": len(remaining_tasks),
            "llm_status": "skipped",
            "llm_metadata": None,
            "generation_method": "exact_small_search",
            "selection": None,
            "selected_tasks": [],
            "latency_ms": 0.0
        }

        if not remaining_tasks:

            return result

        # ==========================================
        # 3. 기존 작업 무결성 검증
        # ==========================================

        valid, reason = (
            self.constraint_filter.validate_plan(
                remaining_tasks,
                remaining_tasks
            )
        )

        if not valid:

            result["status"] = "invalid_tasks"
            result["error"] = reason

            return result

        order_uids = {
            str(order.orderUid)
            for order in orders
        }

        task_order_uids = {
            str(task.order_uid)
            for task in remaining_tasks
        }

        if not task_order_uids.issubset(order_uids):

            result["status"] = "invalid_orders"

            return result

        # ==========================================
        # 4. FIFO 기준 주문 그룹 정렬
        # ==========================================

        group_list = sorted(
            groups.values(),

            key=lambda tasks: (
                -initial_waiting_times.get(
                    str(tasks[0].order_uid),
                    0.0
                ),

                tasks[0].order_id
            )
        )

        ordered_tasks = [
            task
            for group in group_list
            for task in group
        ]

        # ==========================================
        # 5. Baseline 후보 생성 및 형식 변환
        # ==========================================

        baseline_candidates = (
            self.baseline.generate_candidates(
                ordered_tasks
            )
        )

        candidates = {}

        for name, tasks in baseline_candidates.items():

            candidates[name] = {
                "name": name,

                "reason":
                    f"Baseline scheduling strategy: {name}",

                "order_sequence": list(
                    dict.fromkeys(
                        task.order_id
                        for task in tasks
                    )
                ),

                "tasks": tasks
            }

        # ==========================================
        # 6. 가능한 모든 주문 순서 생성
        # ==========================================

        for index, sequence in enumerate(
            permutations(group_list),
            start=1
        ):

            name = f"exact_candidate_{index}"

            plan = [
                task
                for group in sequence
                for task in group
            ]

            candidates[name] = {

                "name": name,

                "reason":
                    "Exact enumeration of remaining orders.",

                "order_sequence": list(
                    dict.fromkeys(
                        task.order_id
                        for task in plan
                    )
                ),

                "tasks": plan
            }

        # ==========================================
        # 7. 현재 고객 대기 시간 계산
        # ==========================================

        updated_waiting_times = {

            uid: initial_waiting_times.get(
                uid,
                0.0
            ) + elapsed_sec

            for uid in task_order_uids
        }

        # ==========================================
        # 8. Constraint / Pareto / JEV 전략 선택
        # ==========================================

        selection = self.selector.select(
            candidates=candidates,
            original_tasks=remaining_tasks,
            initial_waiting_times=updated_waiting_times
        )

        result["selection"] = selection

        selected_name = selection.get(
            "selected_candidate"
        )

        # 후보 딕셔너리에서 실제 작업 목록 추출
        selected_candidate = candidates.get(
            selected_name
        )

        selected_tasks = (

            selected_candidate["tasks"]

            if selected_candidate is not None

            else []
        )

        # ==========================================
        # 9. 최종 계획 검증
        # ==========================================

        if not selected_tasks:

            result["status"] = "no_valid_plan"

        else:

            valid, reason = (
                self.constraint_filter.validate_plan(
                    selected_tasks,
                    remaining_tasks
                )
            )

            if valid:

                result["status"] = "plan_selected"

                result["selected_tasks"] = (
                    selected_tasks
                )

                result["order_sequence"] = list(
                    dict.fromkeys(
                        task.order_id
                        for task in selected_tasks
                    )
                )

            else:

                result["status"] = "invalid_plan"
                result["error"] = reason

        # ==========================================
        # 10. 재계획 소요 시간 기록
        # ==========================================

        result["latency_ms"] = round(
            (
                time.perf_counter()
                - start_time
            ) * 1000,
            2
        )

        return result
