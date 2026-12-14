
from core.task_manager import TaskManager
from core.recovery_manager import RecoveryManager


class RecoverableTaskManager(TaskManager):

    def __init__(self, *args, **kwargs):

        super().__init__(*args, **kwargs)

        self.recovery_manager = RecoveryManager()

        self.recovery_history = []

        self.recovered_task_ids = set()

        self.replacement_count = 0

        self.retry_attempts = 0

        self.held_order_uids = set()

        self.human_intervention_count = 0

    def get_remaining_order_tasks(self, task):

        return [

            current_task

            for current_task in self.tasks

            if (
                current_task.order_uid
                == task.order_uid

                and current_task.status
                in ("pending", "failed")
            )
        ]

    def request_human(self, task, reason):

        self.human_intervention_count += 1

        self.record_event(
            "human_requested",
            task,
            {
                "reason": reason
            }
        )

        self.pause_plan(reason)

        print(
            f"HUMAN REQUESTED | "
            f"Order {task.order_id:03d} | "
            f"{reason}"
        )

        return False

    def hold_order(self, task):

        order_uid = str(task.order_uid)

        self.held_order_uids.add(
            order_uid
        )

        # 완료 작업은 그대로 유지
        for current_task in self.tasks:

            if (
                current_task.order_uid
                == task.order_uid

                and current_task.status
                in ("pending", "failed")
            ):

                current_task.status = "blocked"

        self.record_event(
            "order_held",

            task,

            {
                "reason": "Recovery unavailable.",

                "reservations_retained": True
            }
        )

        self.pause_plan(
            f"Order {task.order_id:03d} held."
        )

        print(
            f"HOLD | "
            f"Order {task.order_id:03d}"
        )

        return False

    def prepare_retry(
        self,
        task,
        failure_result,
        action
    ):

        # 복구 행동 실행 직전 다시 검증
        state = self.recovery_manager.build_state(
            task,
            failure_result,
            self.robot_manager,
            self.inventory
        )

        allowed_actions = (
            self.recovery_manager.get_allowed_actions(
                state
            )
        )

        if action not in allowed_actions:

            return self.request_human(
                task,
                "Recovery conditions changed."
            )

        if task.status != "failed":

            return self.request_human(
                task,
                "Task is not in failed state."
            )

        if (
            self.robot_manager.state.current_task_id
            != task.task_id
        ):

            return self.request_human(
                task,
                "Active task does not match failure."
            )

        # 대체 물품 예약
        if action == "replace_object":

            remaining_tasks = (
                self.get_remaining_order_tasks(
                    task
                )
            )

            success, reason = (
                self.inventory.reserve_replacement(
                    task.order_uid,

                    task.object_id,

                    remaining_tasks
                )
            )

            if not success:

                return self.request_human(
                    task,
                    reason
                )

            self.replacement_count += 1

            self.record_event(
                "object_replaced",

                task,

                {
                    "object_id": task.object_id,

                    "quantity": 1,

                    "inventory":
                        self.inventory.get_snapshot()
                }
            )

            print(
                f"REPLACEMENT RESERVED | "
                f"{task.object_id}"
            )

        elif action != "retry_pick":

            return self.request_human(
                task,
                "Unsupported retry action."
            )

        # 재시도 준비
        task.retry_count += 1

        self.retry_attempts += 1

        task.status = "pending"

        # 가상 환경에서는 실패한 작업 위치를
        # 다음 시도의 기준 위치로 사용
        self.previous_task = task

        self.set_robot_idle()

        self.status = "running"

        self.stop_reason = None

        self.record_event(
            "task_retried",

            task,

            {
                "action": action,

                "retry_count": task.retry_count,

                "max_retries": task.max_retries
            }
        )

        self.record_event(
            "plan_resumed",

            task,

            {
                "reason": action
            }
        )

        print(
            f"RETRY | "
            f"Order {task.order_id:03d} | "
            f"{task.object_id:<12} | "
            f"Retry {task.retry_count}/"
            f"{task.max_retries}"
        )

        return True

    def execute_task(self, task):

        while True:

            previous_result_count = len(
                self.execution_results
            )

            # 기존 Task Manager의 실행 기능 사용
            success = super().execute_task(
                task
            )

            if success:

                if task.retry_count > 0:

                    self.recovered_task_ids.add(
                        task.task_id
                    )

                return True

            # 결과가 불확실한 경우 자동 복구 금지
            if len(
                self.execution_results
            ) == previous_result_count:

                return self.request_human(
                    task,
                    "No confirmed execution result."
                )

            failure_result = (
                self.execution_results[-1]
            )

            if (
                failure_result.task_id
                != task.task_id

                or failure_result.status
                != "failure"
            ):

                return self.request_human(
                    task,
                    "Invalid failure result."
                )

            self.record_event(
                "recovery_requested",

                task,

                {
                    "failure_type":
                        failure_result.failure_type,

                    "retry_count":
                        task.retry_count
                }
            )

            print(
                "\n===== RECOVERY DECISION ====="
            )

            # JEV 복구 판단
            try:

                decision = (
                    self.recovery_manager.decide(
                        task,

                        failure_result,

                        self.robot_manager,

                        self.inventory
                    )
                )

            except Exception:

                return self.request_human(
                    task,
                    "Recovery decision failed."
                )

            self.recovery_history.append(
                decision
            )

            action = decision["action"]

            self.record_event(
                "recovery_decided",
                task,
                decision
            )

            print(
                "Allowed Actions:",
                decision["allowed_actions"]
            )

            print(
                "Decision Method:",
                decision["decision_method"]
            )

            print(
                "JEV Called:",
                decision["jev_called"]
            )

            print(
                "Recovery Action:",
                action
            )

            if decision["jev_result"] is not None:

                print(
                    "JEV Result:",
                    decision["jev_result"]
                )

            # 복구 행동 실행
            if action == "request_human":

                return self.request_human(
                    task,
                    "Human intervention required."
                )

            if action == "hold_order":

                return self.hold_order(
                    task
                )

            if action in (
                "retry_pick",
                "replace_object"
            ):

                try:

                    ready = self.prepare_retry(
                        task,
                        failure_result,
                        action
                    )

                except Exception:

                    return self.request_human(
                        task,
                        "Retry preparation failed."
                    )

                if not ready:

                    return False

                # 동일한 Task ID로 다시 실행
                continue

            return self.request_human(
                task,
                "Unknown recovery action."
            )

    def get_order_results(self):

        results = super().get_order_results()

        for order in results:

            if (
                order["order_uid"]
                in self.held_order_uids
            ):

                order["status"] = "blocked"

        return results

    def get_report(self):

        report = super().get_report()

        failure_results = [

            result

            for result in self.execution_results

            if result.status == "failure"
        ]

        failed_task_ids = {

            result.task_id

            for result in failure_results
        }

        recovered_count = len(
            self.recovered_task_ids
        )

        jev_calls = sum(

            decision["jev_called"]

            for decision in self.recovery_history
        )

        report["summary"].update({

            "blocked_tasks": sum(
                task.status == "blocked"
                for task in self.tasks
            ),

            "execution_attempts":
                len(self.execution_results),

            "failure_events":
                len(failure_results),

            "retry_attempts":
                self.retry_attempts,

            "recovered_tasks":
                recovered_count,

            "replacement_count":
                self.replacement_count,

            "held_orders":
                len(self.held_order_uids),

            "human_interventions":
                self.human_intervention_count,

            "recovery_jev_calls":
                jev_calls,

            "recovery_success_rate": round(
                recovered_count
                / len(failed_task_ids),
                4
            ) if failed_task_ids else None
        })

        report["recovery_history"] = (
            self.recovery_history
        )

        report["recovered_task_ids"] = sorted(
            self.recovered_task_ids
        )

        return report
