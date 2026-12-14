from planner.baseline_planner import BaselinePlanner

from core.rule_based_recovery_manager import (
    RuleBasedRecoveryManager
)

from collections import Counter

from core.order_parser import OrderParser

from core.recoverable_task_manager import (
    RecoverableTaskManager
)

from planner.replanning_manager import (
    ReplanningManager
)

from planner.cost_calculator import (
    CostCalculator
)

from schemas.order import OrderPayload


class RuntimeManager:

    def __init__(
        self,
        robot_manager,
        inventory,
        executor,
        event_manager,
        strategy="fifo"
    ):

        if strategy not in ("fifo", "sjf", "ai"):

            raise ValueError(
                "Unsupported scheduling strategy."
            )

        self.robot_manager = robot_manager

        self.inventory = inventory

        self.executor = executor

        self.event_manager = event_manager

        self.strategy = strategy

        self.parser = OrderParser()

        self.calculator = CostCalculator()

        self.replanner = ReplanningManager(
            self.calculator
        )

        self.baseline = BaselinePlanner(
            self.calculator
        )

        self.replanner = ReplanningManager(
            self.calculator
        )

        # 전체 주문 및 작업 저장
        self.orders = {}

        self.tasks_by_order = {}

        self.arrival_times = {}

        # 주문별 트레이 배정
        self.tray_owners = {}

        self.order_trays = {}

        # 보류 주문 및 완료 시각
        self.held_orders = {}

        self.completion_times = {}

        # 재고 보충 기록
        self.restocked_objects = set()

        # 실행 및 재계획 이력
        self.execution_history = []

        self.planning_history = []

        self.runtime_history = []

        self.executed_task_ids = set()

        self.previous_task = None

        self.elapsed_sec = 0.0

        self.busy_sec = 0.0

        self.idle_sec = 0.0

        self.status = "idle"

        self.stop_reason = None

        self.started = False

    # ==========================================
    # 1. Runtime 이벤트 기록
    # ==========================================

    def log(self, event_type, details=None):

        record = {

            "event_type": event_type,

            "elapsed_sec": round(
                self.elapsed_sec, 2
            ),

            "details": details or {}
        }

        self.runtime_history.append(
            record
        )

        print(
            f"[{self.elapsed_sec:7.2f}s] "
            f"{event_type.upper()} | "
            f"{details or {}}"
        )

    # ==========================================
    # 2. 주문 등록
    # ==========================================

    def register_order(
        self,
        order,
        arrival_sec
    ):

        order_uid = str(order.orderUid)

        if order_uid in self.orders:

            existing = self.orders[
                order_uid
            ]

            if (
                existing.model_dump(mode="json")
                != order.model_dump(mode="json")
            ):

                raise ValueError(
                    "Conflicting order payload."
                )

            self.log(
                "duplicate_order_ignored",
                {
                    "order_id": order.orderId
                }
            )

            return False

        if any(
            existing.orderId == order.orderId

            for existing
            in self.orders.values()
        ):

            raise ValueError(
                "Duplicate numeric order ID."
            )

        tasks = self.parser.parse_orders(
            [order]
        )

        # 실제 트레이가 배정되기 전까지
        # 임시 target 사용
        for task in tasks:

            task.target = "unassigned"

        self.orders[order_uid] = (
            order.model_copy(deep=True)
        )

        self.tasks_by_order[order_uid] = tasks

        self.arrival_times[order_uid] = (
            float(arrival_sec)
        )

        self.log(
            "order_registered",
            {
                "order_id": order.orderId,
                "task_count": len(tasks),
                "arrival_sec": arrival_sec
            }
        )

        return True

    def get_order_status(self, order_uid):

        tasks = self.tasks_by_order[
            order_uid
        ]

        if not tasks:

            return "no_robot_tasks"

        if all(
            task.status == "completed"
            for task in tasks
        ):

            return "completed"

        if order_uid in self.held_orders:

            return "blocked"

        if any(
            task.status == "failed"
            for task in tasks
        ):

            return "failed"

        if any(
            task.status == "completed"
            for task in tasks
        ):

            return "partial"

        return "pending"

    def get_remaining_tasks(self, order_uid):

        return [

            task

            for task
            in self.tasks_by_order[order_uid]

            if task.status != "completed"
        ]

    # ==========================================
    # 3. 트레이 관리
    # ==========================================

    def get_free_trays(self):

        return sorted([

            tray_id

            for tray_id
            in self.robot_manager.state.available_trays

            if tray_id not in self.tray_owners
        ])

    def assign_tray(
        self,
        order_uid,
        tray_id
    ):

        existing_tray = self.order_trays.get(
            order_uid
        )

        if existing_tray is not None:

            if existing_tray != tray_id:

                raise ValueError(
                    "Cannot change an occupied order tray."
                )

            if self.tray_owners.get(
                tray_id
            ) != order_uid:

                raise ValueError(
                    "Tray ownership mismatch."
                )

            return

        if tray_id not in self.get_free_trays():

            raise ValueError(
                "Tray is unavailable."
            )

        self.order_trays[
            order_uid
        ] = tray_id

        self.tray_owners[
            tray_id
        ] = order_uid

        for task in self.get_remaining_tasks(
            order_uid
        ):

            task.target = tray_id

        self.log(
            "tray_assigned",
            {
                "order_id":
                    self.orders[order_uid].orderId,

                "tray_id": tray_id
            }
        )

    def release_tray(
        self,
        order_uid,
        tray_id,
        event_time
    ):

        if (
            self.get_order_status(order_uid)
            != "completed"
        ):

            raise ValueError(
                "Cannot release an incomplete order tray."
            )

        completed_at = self.completion_times[
            order_uid
        ]

        if event_time < completed_at:

            raise ValueError(
                "Tray release occurred before completion."
            )

        if (
            self.order_trays.get(order_uid)
            != tray_id

            or self.tray_owners.get(tray_id)
            != order_uid
        ):

            raise ValueError(
                "Tray ownership mismatch."
            )

        del self.tray_owners[tray_id]

        del self.order_trays[order_uid]

        self.log(
            "tray_released",
            {
                "order_id":
                    self.orders[order_uid].orderId,

                "tray_id": tray_id
            }
        )

    # ==========================================
    # 4. 외부 이벤트 처리
    # ==========================================

    def process_events(self):

        events = self.event_manager.pop_due(
            self.elapsed_sec
        )

        for event in events:

            try:

                payload = event.payload

                if (
                    event.event_type
                    == "order_received"
                ):

                    order = (
                        OrderPayload.model_validate(
                            payload["order"]
                        )
                    )

                    self.register_order(
                        order,
                        event.at_sec
                    )

                elif (
                    event.event_type
                    == "inventory_restocked"
                ):

                    object_id = payload[
                        "object_id"
                    ]

                    quantity = payload[
                        "quantity"
                    ]

                    self.inventory.restock(
                        object_id,
                        quantity
                    )

                    self.restocked_objects.add(
                        object_id
                    )

                    self.log(
                        "inventory_restocked",
                        {
                            "object_id": object_id,
                            "quantity": quantity
                        }
                    )

                elif (
                    event.event_type
                    == "tray_released"
                ):

                    self.release_tray(
                        str(payload["order_uid"]),

                        payload["tray_id"],

                        event.at_sec
                    )

                self.event_manager.record_processed(
                    event=event,

                    processed_at=self.elapsed_sec,

                    status="applied"
                )

            except Exception as error:

                self.event_manager.record_processed(
                    event=event,

                    processed_at=self.elapsed_sec,

                    status="rejected",

                    details={
                        "error_type":
                            type(error).__name__
                    }
                )

                self.log(
                    "event_rejected",
                    {
                        "event_id":
                            event.event_id,

                        "error_type":
                            type(error).__name__
                    }
                )

                self.status = "halted"

                self.stop_reason = (
                    "Runtime event processing failed."
                )

                return False

        return True

    # ==========================================
    # 5. 보류 주문 재활성화
    # ==========================================

    def reactivate_held_orders(self):

        can_schedule, _ = (
            self.robot_manager.can_schedule()
        )

        if not can_schedule:

            return

        for order_uid, hold in list(
            self.held_orders.items()
        ):

            # 재고 부족으로 보류된 주문만
            # 자동 재활성화 허용
            if not hold["auto_reactivate"]:

                continue

            if (
                hold["object_id"]
                not in self.restocked_objects
            ):

                continue

            remaining_tasks = (
                self.get_remaining_tasks(
                    order_uid
                )
            )

            failed_task = next(
                (
                    task

                    for task in remaining_tasks

                    if (
                        task.task_id
                        == hold["failed_task_id"]
                    )
                ),

                None
            )

            if failed_task is None:

                continue

            if (
                failed_task.retry_count
                >= failed_task.max_retries
            ):

                continue

            tray_id = self.order_trays.get(
                order_uid
            )

            if (
                tray_id is None

                or self.tray_owners.get(
                    tray_id
                ) != order_uid

                or not self.robot_manager.is_tray_available(
                    tray_id
                )
            ):

                continue

            requirements = (
                self.inventory.get_requirements(
                    remaining_tasks
                )
            )

            shortages = (
                self.inventory.get_shortages(
                    requirements
                )
            )

            if shortages:

                continue

            # 완료된 작업은 변경하지 않음
            for task in remaining_tasks:

                if task.status == "blocked":

                    task.status = "pending"

            # 보류되었던 실패 작업의 재시도 횟수
            failed_task.retry_count += 1

            del self.held_orders[
                order_uid
            ]

            self.log(
                "order_reactivated",
                {
                    "order_id":
                        self.orders[order_uid].orderId,

                    "remaining_tasks":
                        len(remaining_tasks),

                    "retry_count":
                        failed_task.retry_count,

                    "tray_id": tray_id
                }
            )

        self.restocked_objects.clear()

    # ==========================================
    # 6. 실행 가능한 후보 주문 생성
    # ==========================================

    def get_ready_candidates(self):

        # 현재 활성 예약이 없는 주문 경계에서만 호출
        if self.inventory.reservations:

            raise ValueError(
                "Unexpected active reservations."
            )

        available_stock = (
            self.inventory.get_available()
        )

        free_trays = self.get_free_trays()

        ready_tasks = []

        ordered_uids = sorted(
            self.orders,

            key=lambda uid: (
                self.arrival_times[uid],
                self.orders[uid].orderId
            )
        )

        for order_uid in ordered_uids:

            if self.get_order_status(
                order_uid
            ) not in ("pending", "partial"):

                continue

            tasks = self.get_remaining_tasks(
                order_uid
            )

            if not tasks:

                continue

            if any(
                task.status != "pending"
                for task in tasks
            ):

                continue

            requirements = (
                self.inventory.get_requirements(
                    tasks
                )
            )

            if any(
                quantity > available_stock.get(
                    object_id, 0
                )

                for object_id, quantity
                in requirements.items()
            ):

                continue

            tray_id = self.order_trays.get(
                order_uid
            )

            if tray_id is not None:

                if (
                    self.tray_owners.get(
                        tray_id
                    ) != order_uid

                    or not self.robot_manager.is_tray_available(
                        tray_id
                    )
                ):

                    continue

            else:

                if not free_trays:

                    continue

                tray_id = free_trays.pop(0)

            # 실제 재고가 아닌 계획 수립용 가상 배정
            for object_id, quantity in (
                requirements.items()
            ):

                available_stock[
                    object_id
                ] -= quantity

            for task in tasks:

                candidate = task.model_copy(
                    deep=True
                )

                candidate.target = tray_id

                ready_tasks.append(
                    candidate
                )

        return ready_tasks

    # ==========================================
    # 7. 다음 주문 결정
    # ==========================================


    def choose_next_order(self, ready_tasks):

        if not ready_tasks:

            return None

        ready_uids = {
            str(task.order_uid)
            for task in ready_tasks
        }

        # FIFO / SJF
        if self.strategy in ("fifo", "sjf"):

            candidates = (
                self.baseline.generate_candidates(
                    ready_tasks
                )
            )

            selected_plan = candidates[
                self.strategy
            ]

            metadata = {
                "method": self.strategy,

                "llm_status": "skipped",

                "llm_metadata": None,

                "selection": None
            }

        # LLM + JEV
        else:

            orders = [
                self.orders[uid]

                for uid in self.orders

                if uid in ready_uids
            ]

            initial_waiting_times = {
                uid: -self.arrival_times[uid]

                for uid in ready_uids
            }

            result = self.replanner.replan(
                orders=orders,

                remaining_tasks=ready_tasks,

                initial_waiting_times=(
                    initial_waiting_times
                ),

                elapsed_sec=self.elapsed_sec
            )

            if result["status"] != "plan_selected":

                raise RuntimeError(
                    "No valid runtime plan."
                )

            selected_plan = result[
                "selected_tasks"
            ]

            metadata = {
                "method": "ai",

                "llm_status":
                    result["llm_status"],

                "llm_metadata":
                    result["llm_metadata"],

                "selection":
                    result["selection"],

                "latency_ms":
                    result["latency_ms"]
            }

        selected_uid = str(
            selected_plan[0].order_uid
        )

        selected_tray = (
            selected_plan[0].target
        )

        record = {
            "elapsed_sec":
                self.elapsed_sec,

            "ready_orders":
                len(ready_uids),

            "selected_order_id":
                self.orders[
                    selected_uid
                ].orderId,

            "planned_order_sequence": list(
                dict.fromkeys(
                    task.order_id
                    for task in selected_plan
                )
            ),

            **metadata
        }

        self.planning_history.append(record)

        self.log(
            "order_selected",
            {
                "order_id":
                    self.orders[selected_uid].orderId,

                "ready_orders":
                    len(ready_uids),

                "strategy":
                    self.strategy
            }
        )

        return selected_uid, selected_tray

    def configure_order_manager(self, manager):
        pass

    # ==========================================
    # 8. 개별 주문 실행
    # ==========================================

    def execute_order(
        self,
        order_uid,
        tray_id
    ):

        can_schedule, reason = (
            self.robot_manager.can_schedule()
        )

        if not can_schedule:

            self.stop_reason = reason

            return False

        tasks = self.get_remaining_tasks(
            order_uid
        )

        if any(
            task.task_id
            in self.executed_task_ids

            for task in tasks
        ):

            raise ValueError(
                "Completed task cannot be executed again."
            )

        self.assign_tray(
            order_uid,
            tray_id
        )

        reserved, details = (
            self.inventory.reserve_order(
                order_uid,
                tasks
            )
        )

        if not reserved:

            self.stop_reason = (
                f"Reservation failed: {details}"
            )

            return False

        start_sec = self.elapsed_sec

        manager = RecoverableTaskManager(

            tasks=tasks,

            robot_manager=self.robot_manager,

            inventory=self.inventory,

            executor=self.executor,

            calculator=self.calculator
        )

        # Baseline은 규칙 기반 복구 사용
        # AI 모드는 기존 JEV 복구 사용
        if self.strategy in ("fifo", "sjf"):

            manager.recovery_manager = (
                RuleBasedRecoveryManager()
            )


        # 주문 사이의 전환 비용 유지
        manager.previous_task = (
            self.previous_task
        )

        self.configure_order_manager(manager)

        report = manager.execute_plan()

        recovery_time = getattr(
            manager,
            "recovery_decision_time_sec",
            0.0
        )

        self.elapsed_sec += (
            manager.elapsed_sec
        )

        self.busy_sec += (
            manager.elapsed_sec
            - recovery_time
        )

        # 기존 완료 작업을 보존하면서
        # 이번 실행 결과만 업데이트
        updated_tasks = {

            task.task_id: task

            for task in manager.tasks
        }

        self.tasks_by_order[order_uid] = [

            updated_tasks.get(
                task.task_id,
                task
            )

            for task
            in self.tasks_by_order[order_uid]
        ]

        self.executed_task_ids.update(
            manager.completed_task_ids
        )

        self.previous_task = (
            manager.previous_task
        )

        self.execution_history.append({

            "order_uid": order_uid,

            "order_id":
                self.orders[order_uid].orderId,

            "started_at_sec": start_sec,

            "finished_at_sec":
                self.elapsed_sec,

            "report": report
        })

        # 정상 주문 완료
        if report["status"] == "completed":

            if self.get_order_status(
                order_uid
            ) != "completed":

                raise ValueError(
                    "Incomplete order state."
                )

            if self.inventory.reservations:

                raise ValueError(
                    "Unexpected remaining reservation."
                )

            self.completion_times[
                order_uid
            ] = self.elapsed_sec

            self.log(
                "order_completed",
                {
                    "order_id":
                        self.orders[order_uid].orderId,

                    "tray_id": tray_id,

                    "customer_wait_sec": round(
                        self.elapsed_sec

                        - self.arrival_times[order_uid],

                        2
                    )
                }
            )

            return True

        # 보류된 주문 처리
        if order_uid in manager.held_order_uids:

            return self.handle_held_order(
                order_uid,
                manager
            )

        # 관리자 개입 요청 또는 불확실한 오류
        self.stop_reason = (
            report["stop_reason"]
            or "Order execution interrupted."
        )

        return False

    # ==========================================
    # 9. 보류 주문 처리
    # ==========================================

    def handle_held_order(
        self,
        order_uid,
        manager
    ):

        state = self.robot_manager.state

        if (
            not state.simulation_mode

            or state.emergency_stop

            or not state.workspace_safe

            or state.status != "paused"

            or manager.human_intervention_count > 0

            or not manager.recovery_history

            or not manager.execution_results
        ):

            self.stop_reason = (
                "Unsafe or uncertain held order."
            )

            return False

        decision = manager.recovery_history[-1]

        failure = manager.execution_results[-1]

        if (
            decision["action"] != "hold_order"

            or failure.status != "failure"

            or decision["state"]["task_id"]
            != failure.task_id

            or state.current_task_id
            != failure.task_id

            or state.current_order_uid
            != order_uid
        ):

            self.stop_reason = (
                "Held order state mismatch."
            )

            return False

        failed_task = next(
            (
                task

                for task in manager.tasks

                if task.task_id == failure.task_id
            ),

            None
        )

        if (
            failed_task is None

            or failed_task.status != "blocked"
        ):

            self.stop_reason = (
                "Missing blocked task."
            )

            return False

        confirmed_object_state = (

            (
                failure.object_reusable
                and not failure.object_consumed
            )

            or

            (
                failure.object_consumed
                and not failure.object_reusable
            )
        )

        if not confirmed_object_state:

            self.stop_reason = (
                "Object state uncertain."
            )

            return False

        # 명확한 대체 재고 부족에 의한 보류만
        # 재고 보충 후 자동 재활성화
        auto_reactivate = (

            decision["decision_method"]
            == "rule_based"

            and failure.object_consumed

            and not failure.object_reusable

            and decision["state"][
                "available_replacement_stock"
            ] == 0
        )

        released = self.inventory.release_order(
            order_uid
        )

        self.held_orders[order_uid] = {

            "order_id":
                self.orders[order_uid].orderId,

            "failed_task_id":
                failure.task_id,

            "object_id":
                failed_task.object_id,

            "auto_reactivate":
                auto_reactivate,

            "held_at_sec":
                self.elapsed_sec,

            "released_inventory":
                released
        }

        # 가상 실행 환경에서만 실패 위치를
        # 다음 전환 비용의 기준으로 사용
        self.previous_task = failed_task

        manager.set_robot_idle()

        self.log(
            "order_held",
            {
                "order_id":
                    self.orders[order_uid].orderId,

                "released_inventory": released,

                "auto_reactivate":
                    auto_reactivate,

                "tray_retained": True
            }
        )

        return True

    # ==========================================
    # 10. Runtime 메인 루프
    # ==========================================

    def run(self):

        if self.started:

            raise RuntimeError(
                "Runtime already started."
            )

        self.started = True

        self.status = "running"

        self.log("runtime_started")

        try:

            while True:

                can_schedule, reason = (
                    self.robot_manager.can_schedule()
                )

                if not can_schedule:

                    self.status = "halted"

                    self.stop_reason = reason

                    break

                # 현재 주문이 종료된 경계에서만
                # 외부 이벤트 처리
                if not self.process_events():

                    break

                self.reactivate_held_orders()

                ready_tasks = (
                    self.get_ready_candidates()
                )

                if ready_tasks:

                    selected = (
                        self.choose_next_order(
                            ready_tasks
                        )
                    )

                    order_uid, tray_id = selected

                    success = self.execute_order(
                        order_uid,
                        tray_id
                    )

                    if not success:

                        self.status = "halted"

                        break

                    continue

                # 실행 가능한 주문이 없으면
                # 다음 이벤트 시각까지 가상 시간 이동
                next_time = (
                    self.event_manager.next_event_time()
                )

                if next_time is not None:

                    wait_time = max(
                        0.0,

                        next_time
                        - self.elapsed_sec
                    )

                    self.idle_sec += wait_time

                    self.elapsed_sec += wait_time

                    continue

                unfinished = [

                    uid

                    for uid in self.orders

                    if self.get_order_status(uid)
                    not in (
                        "completed",
                        "no_robot_tasks"
                    )
                ]

                if unfinished:

                    self.status = "waiting_events"

                    self.stop_reason = (
                        "Unfinished orders require "
                        "inventory, trays, or intervention."
                    )

                else:

                    self.status = "completed"

                    self.stop_reason = None

                break

        except Exception as error:

            self.status = "halted"

            self.stop_reason = (
                f"Runtime error: "
                f"{type(error).__name__}: "
                f"{error}"
            )

        self.log(
            "runtime_finished",
            {
                "status": self.status,

                "reason": self.stop_reason
            }
        )

        return self.get_report()

    # ==========================================
    # 11. 전체 실행 결과
    # ==========================================

    def get_report(self):

        order_results = []

        all_tasks = []

        customer_waiting_times = []

        for order_uid, order in (
            self.orders.items()
        ):

            tasks = self.tasks_by_order[
                order_uid
            ]

            all_tasks.extend(tasks)

            completed_tasks = sum(

                task.status == "completed"

                for task in tasks
            )

            completed_at = (
                self.completion_times.get(
                    order_uid
                )
            )

            customer_wait = None

            if completed_at is not None:

                customer_wait = round(

                    completed_at

                    - self.arrival_times[order_uid],

                    2
                )

                customer_waiting_times.append(
                    customer_wait
                )

            order_results.append({

                "order_uid": order_uid,

                "order_id": order.orderId,

                "status":
                    self.get_order_status(
                        order_uid
                    ),

                "total_tasks": len(tasks),

                "completed_tasks":
                    completed_tasks,

                "arrival_sec":
                    self.arrival_times[order_uid],

                "completed_at_sec":
                    completed_at,

                "customer_wait_sec":
                    customer_wait,

                "tray_id":
                    self.order_trays.get(
                        order_uid
                    )
            })

        attempts = [

            attempt

            for execution
            in self.execution_history

            for attempt
            in execution["report"][
                "execution_results"
            ]
        ]

        failure_task_ids = {

            attempt["task_id"]

            for attempt in attempts

            if attempt["status"] == "failure"
        }

        recovered_task_ids = (

            failure_task_ids

            & self.executed_task_ids
        )

        robot_orders = [

            order

            for order in order_results

            if order["total_tasks"] > 0
        ]

        completed_orders = sum(

            order["status"] == "completed"

            for order in robot_orders
        )

        completed_tasks = sum(

            task.status == "completed"

            for task in all_tasks
        )

        return {

            "status": self.status,

            "stop_reason": self.stop_reason,

            "simulation_mode": True,

            "execution_authorized": False,

            "strategy": self.strategy,

            "summary": {

                "total_orders":
                    len(self.orders),

                "robot_orders":
                    len(robot_orders),

                "completed_orders":
                    completed_orders,

                "total_tasks":
                    len(all_tasks),

                "completed_tasks":
                    completed_tasks,

                "held_orders":
                    len(self.held_orders),

                "blocked_tasks": sum(
                    task.status == "blocked"

                    for task in all_tasks
                ),

                "order_completion_rate": round(

                    completed_orders
                    / len(robot_orders),

                    4

                ) if robot_orders else None,

                "task_completion_rate": round(

                    completed_tasks
                    / len(all_tasks),

                    4

                ) if all_tasks else None,

                "execution_attempts":
                    len(attempts),

                "failure_events": sum(

                    attempt["status"] == "failure"

                    for attempt in attempts
                ),

                "recovered_tasks":
                    len(recovered_task_ids),

                "recovery_success_rate": round(

                    len(recovered_task_ids)
                    / len(failure_task_ids),

                    4

                ) if failure_task_ids else None,

                "total_elapsed_sec": round(
                    self.elapsed_sec,
                    2
                ),

                "robot_busy_sec": round(
                    self.busy_sec,
                    2
                ),

                "robot_idle_sec": round(
                    self.idle_sec,
                    2
                ),

                "average_customer_wait_sec": round(

                    sum(customer_waiting_times)
                    / len(customer_waiting_times),

                    2

                ) if customer_waiting_times else None,

                "max_customer_wait_sec": max(
                    customer_waiting_times

                ) if customer_waiting_times else None,

                "processed_events":
                    len(self.event_manager.history),

                "reactivated_orders": sum(

                    record["event_type"]
                    == "order_reactivated"

                    for record
                    in self.runtime_history
                )
            },

            "orders": order_results,

            "tasks": [

                task.model_dump(mode="json")

                for task in all_tasks
            ],

            "held_orders":
                self.held_orders,

            "tray_owners":
                self.tray_owners,

            "free_trays":
                self.get_free_trays(),

            "inventory":
                self.inventory.get_snapshot(),

            "robot_state":
                self.robot_manager.get_snapshot(),

            "external_event_history":
                self.event_manager.history,

            "runtime_history":
                self.runtime_history,

            "planning_history":
                self.planning_history,

            "execution_history":
                self.execution_history
        }
