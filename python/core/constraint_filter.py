
from collections import defaultdict


class ConstraintFilter:

    def validate_plan(
        self,
        plan,
        original_tasks
    ):

        if not plan:
            return False, "Empty plan."

        if len(plan) != len(original_tasks):
            return False, "Incorrect task count."

        expected = {
            task.task_id: task
            for task in original_tasks
        }

        if len(expected) != len(original_tasks):
            return False, "Duplicate original task IDs."

        actual_ids = [
            task.task_id for task in plan
        ]

        # 중복 작업 확인
        if len(actual_ids) != len(set(actual_ids)):
            return False, "Duplicate tasks."

        # 작업 누락 및 존재하지 않는 작업 확인
        if set(actual_ids) != set(expected):
            return False, "Missing or unknown tasks."

        # 원본 작업 정보 변경 여부 확인
        for task in plan:

            original = expected[task.task_id]

            if task.model_dump() != original.model_dump():
                return False, "Modified task information."

            if task.status != "pending":
                return False, "Task is not pending."

        # 주문별 작업 순서 확인
        original_groups = defaultdict(list)
        actual_groups = defaultdict(list)

        for task in original_tasks:
            original_groups[task.order_uid].append(
                task.task_id
            )

        for task in plan:
            actual_groups[task.order_uid].append(
                task.task_id
            )

        if dict(original_groups) != dict(actual_groups):
            return False, "Modified intra-order sequence."

        # 서로 다른 주문의 작업 혼합 방지
        finished_orders = set()
        current_order = None

        for task in plan:

            order_uid = task.order_uid

            if order_uid != current_order:

                if order_uid in finished_orders:
                    return False, "Interleaved orders."

                if current_order is not None:
                    finished_orders.add(current_order)

                current_order = order_uid

        return True, "Valid plan."

    def filter_candidates(
        self,
        candidates,
        original_tasks
    ):

        valid_candidates = {}
        rejected_candidates = {}

        seen_signatures = {}

        for candidate_id, candidate in candidates.items():

            plan = candidate["tasks"]

            is_valid, reason = self.validate_plan(
                plan,
                original_tasks
            )

            if not is_valid:

                rejected_candidates[candidate_id] = reason

                continue

            # 작업 순서를 기반으로 중복 판단
            signature = tuple(
                task.task_id for task in plan
            )

            if signature in seen_signatures:

                existing_id = seen_signatures[signature]

                valid_candidates[existing_id][
                    "sources"
                ].append(candidate_id)

                continue

            seen_signatures[signature] = candidate_id

            valid_candidates[candidate_id] = {
                **candidate,
                "sources": [candidate_id]
            }

        return {
            "valid_candidates": valid_candidates,
            "rejected_candidates": rejected_candidates
        }
