
from collections import Counter, defaultdict

from core.recoverable_task_manager import (
    RecoverableTaskManager
)

from planner.replanning_manager import (
    ReplanningManager
)


class DynamicTaskManager(
    RecoverableTaskManager
):

    def __init__(
        self,
        *args,
        orders,
        initial_waiting_times,
        **kwargs
    ):

        super().__init__(*args, **kwargs)

        self.orders = list(orders)

        self.initial_waiting_times = (
            initial_waiting_times.copy()
        )

        self.replanning_manager = (
            ReplanningManager(
                self.calculator
            )
        )

        self.replanning_history = []

        self.replanning_attempts = 0

        self.replanning_successes = 0

        self.released_inventory_history = []

        self.executed_task_sequence = []

    def execute_task(self, task):

        success = super().execute_task(
            task
        )

        if success:

            self.executed_task_sequence.append(
                task.task_id
            )

        return success

    def get_pending_tasks(self):

        return [
            task

            for task in self.tasks

            if task.status == "pending"

            and str(task.order_uid)
            not in self.held_order_uids
        ]

    def can_replan_after_hold(self, task):

        state = self.robot_manager.state

        if not state.simulation_mode:

            return False, "Simulation only."

        if state.emergency_stop:

            return False, "Emergency stop active."

        if not state.workspace_safe:

            return False, "Unsafe workspace."

        if state.status != "paused":

            return False, "Robot is not paused."

        if self.human_intervention_count > 0:

            return False, "Human inspection required."

        if (
            state.current_task_id
            != task.task_id
        ):

            return False, "Active task mismatch."

        if (
            state.current_order_uid
            != str(task.order_uid)
        ):

            return False, "Active order mismatch."

        if (
            str(task.order_uid)
            not in self.held_order_uids
        ):

            return False, "Order is not held."

        if task.status != "blocked":

            return False, "Task is not blocked."

        if not self.recovery_history:

            return False, "Missing recovery decision."

        decision = self.recovery_history[-1]

        if decision["action"] != "hold_order":

            return False, "Recovery did not authorize hold."

        if (
            decision["state"]["task_id"]
            != task.task_id
        ):

            return False, "Recovery task mismatch."

        if not self.execution_results:

            return False, "Missing execution result."

        failure = self.execution_results[-1]

        if (
            failure.task_id != task.task_id
            or failure.status != "failure"
        ):

            return False, "Invalid failure result."

        # 물품이 안전하게 처리되었음을 나타내는
        # 가상 실행 결과만 허용
        if not (
            (
                failure.object_reusable
                and not failure.object_consumed
            )
            or (
                failure.object_consumed
                and not failure.object_reusable
            )
        ):

            return False, "Object state uncertain."

        return True, "Replanning is permitted."

    def validate_pending_reservations(
        self,
        pending_tasks,
        excluded_order_uid=None
    ):

        grouped = defaultdict(list)

        tray_owners = {}

        # 완료 / 보류 작업의 트레이도 유지
        for task in self.tasks:

            order_uid = str(task.order_uid)

            previous_owner = tray_owners.get(
                task.target
            )

            if (
                previous_owner is not None
                and previous_owner != order_uid
            ):

                return False, "Conflicting tray ownership."

            tray_owners[task.target] = (
                order_uid
            )

        for task in pending_tasks:

            if task.status != "pending":

                return False, "Invalid pending task."

            if not self.robot_manager.is_tray_available(
                task.target
            ):

                return False, "Pending tray unavailable."

            grouped[str(task.order_uid)].append(
                task
            )

        expected = {
            order_uid: dict(
                Counter(
                    task.object_id
                    for task in tasks
                )
            )

            for order_uid, tasks
            in grouped.items()
        }

        actual = {
            order_uid: reservation.copy()

            for order_uid, reservation
            in self.inventory.reservations.items()

            if order_uid != excluded_order_uid
        }

        if expected != actual:

            return False, "Reservation mismatch."

        if any(
            quantity < 0

            for quantity
            in self.inventory.get_available().values()
        ):

            return False, "Invalid inventory state."

        return True, "Pending reservations are valid."

    def release_held_inventory(self, task):

        order_uid = str(task.order_uid)

        released = self.inventory.release_order(
            order_uid
        )

        record = {
            "order_uid": order_uid,

            "order_id": task.order_id,

            "released": released
        }

        self.released_inventory_history.append(
            record
        )

        self.record_event(
            "inventory_released",
            task,
            record
        )

        print(
            "RELEASED INVENTORY | "
            f"Order {task.order_id:03d} | "
            f"{released}"
        )

    def replan_after_hold(self, task):

        allowed, reason = (
            self.can_replan_after_hold(
                task
            )
        )

        if not allowed:

            self.request_human(
                task,
                reason
            )

            return None

        pending_tasks = self.get_pending_tasks()

        # 기존 보류 주문의 예약을 제외했을 때
        # 나머지 예약이 정확한지 먼저 확인
        valid, reason = (
            self.validate_pending_reservations(
                pending_tasks,

                excluded_order_uid=str(
                    task.order_uid
                )
            )
        )

        if not valid:

            self.request_human(
                task,
                reason
            )

            return None

        # 보류 주문의 미사용 예약 재고만 해제
        self.release_held_inventory(
            task
        )

        # 재계획할 작업이 없으면 종료
        if not pending_tasks:

            return []

        self.replanning_attempts += 1

        self.record_event(
            "replanning_started",

            task,

            {
                "remaining_tasks":
                    len(pending_tasks),

                "held_order_uids":
                    sorted(self.held_order_uids)
            }
        )

        print("\n===== DYNAMIC REPLANNING =====")

        print(
            "Remaining Tasks:",
            len(pending_tasks)
        )

        print(
            "Held Orders:",
            len(self.held_order_uids)
        )

        try:

            replanning_result = (
                self.replanning_manager.replan(
                    orders=self.orders,

                    remaining_tasks=pending_tasks,

                    initial_waiting_times=(
                        self.initial_waiting_times
                    ),

                    elapsed_sec=self.elapsed_sec
                )
            )

            selected_plan = replanning_result[
                "selected_tasks"
            ]

            # 실행 이력을 JSON으로 저장할 수 있도록 변환
            history = {
                **replanning_result,

                "selected_tasks": [

                    pending_task.model_dump(
                        mode="json"
                    )

                    for pending_task
                    in selected_plan
                ]
            }

            self.replanning_history.append(
                history
            )

            if (
                replanning_result["status"]
                != "plan_selected"
            ):

                raise RuntimeError(
                    "No valid replanning result."
                )

            # AI 호출 이후 상태 재검증
            allowed, reason = (
                self.can_replan_after_hold(
                    task
                )
            )

            if not allowed:

                raise RuntimeError(reason)

            valid, reason = (
                self.validate_pending_reservations(
                    selected_plan
                )
            )

            if not valid:

                raise RuntimeError(reason)

        except Exception as error:

            self.record_event(
                "replanning_failed",

                task,

                {
                    "error_type":
                        type(error).__name__
                }
            )

            self.request_human(
                task,
                "Dynamic replanning failed."
            )

            return None

        # 기존 작업 객체를 유지
        task_map = {
            pending_task.task_id: pending_task

            for pending_task in pending_tasks
        }

        updated_queue = [

            task_map[pending_task.task_id]

            for pending_task in selected_plan
        ]

        # 실패한 작업 위치를 전환 비용의 기준으로 사용
        # 현재는 가상 실행 환경의 위치 가정
        self.previous_task = task

        self.set_robot_idle()

        self.status = "running"

        self.stop_reason = None

        self.replanning_successes += 1

        self.record_event(
            "replanning_completed",

            details={
                "remaining_tasks":
                    len(updated_queue),

                "order_sequence":
                    replanning_result[
                        "order_sequence"
                    ],

                "latency_ms":
                    replanning_result[
                        "latency_ms"
                    ]
            }
        )

        self.record_event(
            "plan_resumed",

            details={
                "reason":
                    "dynamic_replanning"
            }
        )

        print(
            "LLM Status:",
            replanning_result["llm_status"]
        )

        print(
            "Selection Method:",
            replanning_result["selection"][
                "selection_method"
            ]
        )

        print(
            "New Order Sequence:",
            replanning_result["order_sequence"]
        )

        print(
            "Replanning Latency:",
            replanning_result["latency_ms"],
            "ms"
        )

        print("PLAN RESUMED")

        return updated_queue

    def execute_plan(self):

        if self.plan_started:

            raise RuntimeError(
                "This plan has already been started."
            )

        valid, reason = (
            self.validate_execution_plan()
        )

        if not valid:

            self.status = "held"

            self.stop_reason = reason

            print(
                f"Execution held: {reason}"
            )

            return self.get_report()

        self.plan_started = True

        self.status = "running"

        self.record_event(
            "plan_started",

            details={
                "total_tasks": len(self.tasks)
            }
        )

        # 실제 실행 순서는 별도 큐에서 관리
        queue = list(self.tasks)

        while queue:

            task = queue.pop(0)

            if task.status != "pending":

                self.request_human(
                    task,
                    "Unexpected task status."
                )

                return self.get_report()

            success = self.execute_task(
                task
            )

            if success:

                continue

            # 안전 문제 또는 관리자 개입 요청은
            # 전체 작업 중단
            if (
                str(task.order_uid)
                not in self.held_order_uids
            ):

                return self.get_report()

            # 해당 주문이 보류된 경우에만 재계획
            updated_queue = (
                self.replan_after_hold(
                    task
                )
            )

            if updated_queue is None:

                return self.get_report()

            # 남은 작업 계획 교체
            queue = updated_queue

        # 실행 가능한 모든 작업 처리 완료
        if self.held_order_uids:

            self.status = "completed_with_held_orders"

            self.stop_reason = (
                "Some orders require later recovery."
            )

        else:

            self.status = "completed"

            self.stop_reason = None

        self.set_robot_idle()

        self.record_event(
            "plan_completed",

            details={
                "status": self.status,

                "completed_tasks":
                    len(self.completed_task_ids),

                "held_orders":
                    len(self.held_order_uids)
            }
        )

        return self.get_report()

    def get_report(self):

        report = super().get_report()

        report["summary"].update({

            "replanning_attempts":
                self.replanning_attempts,

            "replanning_successes":
                self.replanning_successes,

            "replanning_success_rate": round(
                self.replanning_successes
                / self.replanning_attempts,
                4
            ) if self.replanning_attempts else None,

            "replanning_latency_ms": round(
                sum(
                    record["latency_ms"]

                    for record
                    in self.replanning_history
                ),
                2
            ),

            "released_inventory_count": sum(
                sum(
                    record["released"].values()
                )

                for record
                in self.released_inventory_history
            )
        })

        report["replanning_history"] = (
            self.replanning_history
        )

        report["released_inventory_history"] = (
            self.released_inventory_history
        )

        report["executed_task_sequence"] = (
            self.executed_task_sequence
        )

        return report
