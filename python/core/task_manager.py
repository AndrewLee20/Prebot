
from collections import defaultdict, Counter

from schemas.execution import ExecutionEvent

from core.constraint_filter import (
    ConstraintFilter
)

from planner.cost_calculator import (
    CostCalculator
)


class TaskManager:

    def __init__(
        self,
        tasks,
        robot_manager,
        inventory,
        executor,
        calculator=None
    ):

        # 원본 작업 데이터 보호
        self.tasks = [
            task.model_copy(deep=True)
            for task in tasks
        ]

        self.robot_manager = robot_manager
        self.inventory = inventory
        self.executor = executor

        self.calculator = (
            calculator
            if calculator is not None
            else CostCalculator()
        )

        self.events = []

        self.execution_results = []

        self.completed_task_ids = set()

        self.elapsed_sec = 0.0

        self.previous_task = None

        self.plan_started = False

        self.status = "pending"

        self.stop_reason = None

    def record_event(
        self,
        event_type,
        task=None,
        details=None
    ):

        event = ExecutionEvent(
            event_type=event_type,

            task_id=(
                task.task_id
                if task is not None
                else None
            ),

            order_uid=(
                str(task.order_uid)
                if task is not None
                else None
            ),

            order_id=(
                task.order_id
                if task is not None
                else None
            ),

            details={
                "simulated_elapsed_sec":
                    round(self.elapsed_sec, 2),

                **(details or {})
            }
        )

        self.events.append(event)

    def validate_execution_plan(self):

        if not self.tasks:

            return False, "Empty task plan."

        constraint_filter = ConstraintFilter()

        valid, reason = (
            constraint_filter.validate_plan(
                self.tasks,
                self.tasks
            )
        )

        if not valid:

            return False, reason

        can_schedule, reason = (
            self.robot_manager.can_schedule()
        )

        if not can_schedule:

            return False, reason

        grouped_tasks = defaultdict(list)

        tray_owners = {}

        for task in self.tasks:

            order_uid = str(task.order_uid)

            grouped_tasks[order_uid].append(
                task
            )

            if not self.robot_manager.is_tray_available(
                task.target
            ):

                return (
                    False,
                    f"Unavailable tray: {task.target}"
                )

            owner = tray_owners.get(
                task.target
            )

            if (
                owner is not None
                and owner != order_uid
            ):

                return (
                    False,
                    "Tray assigned to multiple orders."
                )

            tray_owners[task.target] = order_uid

        # 주문별 예약 재고와 실행 계획 비교
        expected_reservations = {}

        for order_uid, order_tasks in (
            grouped_tasks.items()
        ):

            expected_reservations[order_uid] = dict(
                Counter(
                    task.object_id
                    for task in order_tasks
                )
            )

        if (
            expected_reservations
            != self.inventory.reservations
        ):

            return (
                False,
                "Task plan does not match reservations."
            )

        if any(
            quantity < 0

            for quantity
            in self.inventory.get_available().values()
        ):

            return (
                False,
                "Invalid inventory reservations."
            )

        return True, "Execution plan is valid."

    def check_task_readiness(self, task):

        can_schedule, reason = (
            self.robot_manager.can_schedule()
        )

        if not can_schedule:

            return False, reason

        if task.status != "pending":

            return (
                False,
                "Task is not pending."
            )

        if task.task_id in self.completed_task_ids:

            return (
                False,
                "Task already completed."
            )

        if not self.robot_manager.is_tray_available(
            task.target
        ):

            return (
                False,
                "Target tray unavailable."
            )

        order_uid = str(task.order_uid)

        reservation = (
            self.inventory.reservations.get(
                order_uid,
                {}
            )
        )

        if reservation.get(
            task.object_id, 0
        ) < 1:

            return (
                False,
                "Reserved object unavailable."
            )

        if self.inventory.stock.get(
            task.object_id, 0
        ) < 1:

            return (
                False,
                "Physical inventory unavailable."
            )

        return True, "Task is ready."

    def calculate_switching_cost(self, task):

        overhead = 0.0

        if self.previous_task is not None:

            if (
                self.previous_task.object_id
                != task.object_id
            ):

                overhead += (
                    self.calculator.ITEM_SWITCH_COST
                )

            if (
                self.previous_task.target
                != task.target
            ):

                overhead += (
                    self.calculator.TRAY_SWITCH_COST
                )

        return overhead

    def set_robot_idle(self):

        state = self.robot_manager.state

        state.current_task_id = None
        state.current_order_uid = None

        if state.emergency_stop:

            state.status = "emergency_stopped"

        elif not state.workspace_safe:

            state.status = "paused"

        else:

            state.status = "idle"

    def pause_plan(self, reason):

        self.status = "paused"

        self.stop_reason = reason

        state = self.robot_manager.state

        if state.emergency_stop:

            state.status = "emergency_stopped"

        elif state.status != "error":

            state.status = "paused"

        self.record_event(
            "plan_paused",

            details={
                "reason": reason
            }
        )

    def execute_task(self, task):

        ready, reason = (
            self.check_task_readiness(task)
        )

        if not ready:

            self.pause_plan(reason)

            return False

        state = self.robot_manager.state

        order_uid = str(task.order_uid)

        switching_cost = (
            self.calculate_switching_cost(
                task
            )
        )

        self.elapsed_sec += switching_cost

        # 작업 시작
        task.status = "running"

        state.status = "running"

        state.current_task_id = task.task_id

        state.current_order_uid = order_uid

        self.record_event(
            "task_started",

            task,

            {
                "object_id": task.object_id,

                "target": task.target,

                "switching_cost_sec":
                    switching_cost
            }
        )

        print(
            f"START | "
            f"Order {task.order_id:03d} | "
            f"{task.object_id:<12} | "
            f"{task.target}"
        )

        try:

            result = self.executor.execute(
                task
            )

            if result.task_id != task.task_id:

                raise ValueError(
                    "Execution result task ID mismatch."
                )

            self.elapsed_sec += (
                result.duration_sec
            )

            # 실제 소비된 물품만 재고 차감
            if result.object_consumed:

                self.inventory.consume_reserved(
                    order_uid,
                    task.object_id,
                    1
                )

        except Exception as error:

            # 결과가 불확실하면 추가 실행 금지
            task.status = "failed"

            state.status = "error"

            self.record_event(
                "task_failed",

                task,

                {
                    "error_type":
                        type(error).__name__,

                    "inventory_reconciliation_required":
                        True
                }
            )

            self.pause_plan(
                "Execution or inventory state uncertain."
            )

            return False

        self.execution_results.append(
            result
        )

        # 정상 작업 완료
        if result.status == "success":

            task.status = "completed"

            self.completed_task_ids.add(
                task.task_id
            )

            self.previous_task = task

            self.record_event(
                "task_completed",

                task,

                result.model_dump(
                    mode="json"
                )
            )

            self.set_robot_idle()

            print(
                f"DONE  | "
                f"Order {task.order_id:03d} | "
                f"{task.object_id:<12} | "
                f"Elapsed: {self.elapsed_sec:.1f}s"
            )

            return True

        # 작업 실패 처리
        task.status = "failed"

        if result.failure_type == "workspace_unsafe":

            state.workspace_safe = False

        if result.failure_type == "robot_error":

            state.status = "error"

        self.record_event(
            "task_failed",

            task,

            result.model_dump(
                mode="json"
            )
        )

        print(
            f"FAIL  | "
            f"Order {task.order_id:03d} | "
            f"{task.object_id:<12} | "
            f"{result.failure_type}"
        )

        self.pause_plan(
            f"Task failure: {result.failure_type}"
        )

        # 복구 모듈에서 실패 작업을 확인하도록
        # 현재 작업 ID와 주문 UID를 유지
        return False

    def execute_plan(self):

        # 동일한 TaskManager에서 계획 중복 실행 방지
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

        for task in self.tasks:

            success = self.execute_task(
                task
            )

            if not success:

                break

        else:

            self.status = "completed"

            self.record_event(
                "plan_completed",

                details={
                    "completed_tasks":
                        len(self.completed_task_ids)
                }
            )

        return self.get_report()

    def get_order_results(self):

        grouped_tasks = defaultdict(list)

        for task in self.tasks:

            grouped_tasks[task.order_uid].append(
                task
            )

        results = []

        for order_uid, tasks in (
            grouped_tasks.items()
        ):

            completed = sum(
                task.status == "completed"
                for task in tasks
            )

            if completed == len(tasks):

                status = "completed"

            elif any(
                task.status == "failed"
                for task in tasks
            ):

                status = "failed"

            elif completed > 0:

                status = "partial"

            else:

                status = "pending"

            results.append({
                "order_uid": str(order_uid),

                "order_id": tasks[0].order_id,

                "status": status,

                "total_tasks": len(tasks),

                "completed_tasks": completed
            })

        return results

    def get_report(self):

        completed = sum(
            task.status == "completed"
            for task in self.tasks
        )

        failed = sum(
            task.status == "failed"
            for task in self.tasks
        )

        pending = sum(
            task.status == "pending"
            for task in self.tasks
        )

        attempted = len(
            self.execution_results
        )

        successful_attempts = sum(
            result.status == "success"

            for result
            in self.execution_results
        )

        order_results = (
            self.get_order_results()
        )

        return {
            "status": self.status,

            "stop_reason": self.stop_reason,

            "simulation_mode": True,

            "execution_authorized": False,

            "summary": {
                "total_tasks": len(self.tasks),

                "completed_tasks": completed,

                "failed_tasks": failed,

                "pending_tasks": pending,

                "completed_orders": sum(
                    order["status"] == "completed"

                    for order
                    in order_results
                ),

                "task_completion_rate": round(
                    completed / len(self.tasks),
                    4
                ) if self.tasks else 0.0,

                "attempt_success_rate": round(
                    successful_attempts / attempted,
                    4
                ) if attempted else None,

                "total_execution_sec": round(
                    self.elapsed_sec,
                    2
                )
            },

            "orders": order_results,

            "tasks": [
                task.model_dump(mode="json")
                for task in self.tasks
            ],

            "execution_results": [
                result.model_dump(mode="json")

                for result
                in self.execution_results
            ],

            "events": [
                event.model_dump(mode="json")

                for event
                in self.events
            ],

            "final_robot_state":
                self.robot_manager.get_snapshot(),

            "final_inventory":
                self.inventory.get_snapshot()
        }
