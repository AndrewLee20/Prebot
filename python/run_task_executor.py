
import json
import argparse
import time

from pathlib import Path

from schemas.task import RobotTask

from core.robot_state_manager import (
    RobotStateManager
)

from core.inventory_manager import (
    InventoryManager
)

from core.constraint_filter import (
    ConstraintFilter
)

from core.dynamic_task_manager import (
    DynamicTaskManager
)

from datetime import datetime

from core.order_parser import OrderParser

from planner.cost_calculator import (
    CostCalculator
)

from executor.simulated_executor import (
    SimulatedRobotExecutor
)


BASE_DIR = Path(__file__).resolve().parent


def print_inventory(snapshot):

    print(
        f"{'Object':<15}"
        f"{'Stock':>10}"
        f"{'Reserved':>12}"
        f"{'Available':>12}"
    )

    for object_id in snapshot["stock"]:

        print(
            f"{object_id:<15}"
            f"{snapshot['stock'][object_id]:>10}"
            f"{snapshot['reserved'][object_id]:>12}"
            f"{snapshot['available'][object_id]:>12}"
        )


def load_plan():

    path = (
        BASE_DIR
        / "data"
        / "inventory_scheduler_results.json"
    )

    with path.open(
        "r",
        encoding="utf-8"
    ) as file:

        return json.load(file)


def main():

    argument_parser = argparse.ArgumentParser()

    argument_parser.add_argument(
        "--scenario",

        choices=[
            "success",
            "pick_failed",
            "object_damaged",
            "replacement_shortage"
        ],

        default="success"
    )

    args = argument_parser.parse_args()

    start_time = time.perf_counter()

    print("\n===== PREBOT TASK EXECUTOR =====")

    print(f"Scenario: {args.scenario}")

    print("Simulation Mode: True")

    # 1. 이전 스케줄링 결과 불러오기
    plan_data = load_plan()

    if plan_data["status"] != "plan_selected":

        print("No selected plan available.")

        return

    tasks = [
        RobotTask.model_validate(task)

        for task
        in plan_data["selected_tasks"]
    ]

    if not tasks:

        print("No tasks to execute.")

        return

    # 기존 선택 후보와 실행 계획이 동일한지 검증
    selected_id = plan_data[
        "selection"
    ]["selected_candidate"]

    original_tasks = [
        RobotTask.model_validate(task)

        for task
        in plan_data["candidates"][
            selected_id
        ]["tasks"]
    ]

    valid, reason = (
        ConstraintFilter().validate_plan(
            tasks,
            original_tasks
        )
    )

    if not valid:

        raise ValueError(reason)

    if [
        task.task_id for task in tasks
    ] != [
        task.task_id for task in original_tasks
    ]:

        raise ValueError(
            "Selected task sequence was modified."
        )

    # 2. 로봇 및 초기 재고 상태 로드
    environment = (
        RobotStateManager.load_environment(
            BASE_DIR
            / "data"
            / "robot_state.json"
        )
    )

    robot_manager = RobotStateManager(
        environment.robot
    )

    inventory = InventoryManager(
        environment.inventory
    )

    can_schedule, reason = (
        robot_manager.can_schedule()
    )

    if not can_schedule:

        print(f"Execution held: {reason}")

        return

    if (
        inventory.get_snapshot()
        != plan_data["initial_inventory"]
    ):

        print(
            "Inventory changed after planning. "
            "Run the inventory scheduler again."
        )

        return

    # 3. 저장된 계획의 재고 예약 복원
    allocation = inventory.allocate_orders(
        tasks,
        robot_manager
    )

    if allocation["blocked_orders"]:

        print(
            "Cannot restore inventory reservations."
        )

        print(allocation["blocked_orders"])

        return

    if len(allocation["ready_tasks"]) != len(tasks):

        raise ValueError(
            "Incomplete task reservation."
        )

    if (
        inventory.get_snapshot()
        != plan_data["inventory"]
    ):

        raise ValueError(
            "Restored inventory does not match "
            "the selected plan."
        )
        # 대체 재고 부족 테스트
    if args.scenario == "replacement_shortage":

        failure_task = tasks[
            min(2, len(tasks) - 1)
        ]

        object_id = failure_task.object_id

        reserved_quantity = (
            inventory.get_reserved()[
                object_id
            ]
        )

        previous_stock = inventory.stock[
            object_id
        ]

        # 시뮬레이션 전용 재고 변경
        # 예약된 물품만 남기고 여분 재고 제거
        inventory.stock[object_id] = (
            reserved_quantity
        )

        print("\n===== SIMULATED STOCK CHANGE =====")

        print(
            f"{object_id}: "
            f"{previous_stock} -> "
            f"{reserved_quantity}"
        )

        print(
            "No spare replacement inventory."
        )

    initial_inventory = (
        inventory.get_snapshot()
    )

    print("\n===== INITIAL EXECUTION STATE =====")

    print(f"Total Tasks: {len(tasks)}")

    print_inventory(initial_inventory)

    # 4. 실패 시나리오 설정
    failure_scenarios = {}

    if args.scenario != "success":

        # 가능한 경우 세 번째 작업에서 실패 발생
        failure_task = tasks[
            min(2, len(tasks) - 1)
        ]

        if args.scenario == "pick_failed":

            scenario = {
                "failure_type": "pick_failed",

                "duration_sec": 3.0,

                "object_consumed": False,

                "object_reusable": True,

                "message":
                    "Failed to grasp the object."
            }

        else:

            scenario = {
                "failure_type": "object_damaged",

                "duration_sec": 5.0,

                "object_consumed": True,

                "object_reusable": False,

                "message":
                    "Object damaged and removed "
                    "from usable stock."
            }

        failure_scenarios[
            failure_task.task_id
        ] = [scenario]

        print("\n===== FAILURE SCENARIO =====")

        print(
            "Failure Order:",
            failure_task.order_id
        )

        print(
            "Failure Object:",
            failure_task.object_id
        )

        print(
            "Failure Type:",
            scenario["failure_type"]
        )

    # 5. 실행 모듈 및 Task Manager 생성
    calculator = CostCalculator()

    executor = SimulatedRobotExecutor(
        calculator=calculator,

        failure_scenarios=failure_scenarios
    )


    # 기존 주문 정보 로드
    orders = OrderParser().load_orders(
        BASE_DIR / "data" / "orders.json"
    )

    orders.sort(
        key=lambda order: datetime.combine(
            order.orderDate,
            order.orderTime
        )
    )

    planned_order_uids = {
        task.order_uid
        for task in tasks
    }

    simulation_time = max(
        datetime.combine(
            order.orderDate,
            order.orderTime
        )
        for order in orders
    )

    initial_waiting_times = {

        str(order.orderUid): (

            simulation_time

            - datetime.combine(
                order.orderDate,
                order.orderTime
            )

        ).total_seconds()

        for order in orders

        if order.orderUid in planned_order_uids
    }

    # 동적 재계획 기능이 추가된 Task Manager
    task_manager = DynamicTaskManager(

        tasks=tasks,

        robot_manager=robot_manager,

        inventory=inventory,

        executor=executor,

        calculator=calculator,

        orders=orders,

        initial_waiting_times=(
            initial_waiting_times
        )
    )


    # 6. 작업 계획 실행
    print("\n===== TASK EXECUTION =====")

    report = task_manager.execute_plan()

    report["scenario"] = args.scenario

    report["initial_inventory"] = (
        initial_inventory
    )

    report["selected_strategy"] = selected_id

    report["predicted_metrics"] = (
        plan_data["selection"][
            "selected_metrics"
        ]
    )

    report["wall_clock_ms"] = round(
        (
            time.perf_counter()
            - start_time
        ) * 1000,

        2
    )

    # 7. 실행 결과 출력
    print("\n===== EXECUTION SUMMARY =====")

    print(f"Status: {report['status']}")

    print(
        f"Stop Reason: {report['stop_reason']}"
    )

    for key, value in (
        report["summary"].items()
    ):

        print(f"{key}: {value}")

    print("\n===== ORDER RESULTS =====")

    for order in report["orders"]:

        print(
            f"Order {order['order_id']:03d} | "
            f"{order['status']} | "
            f"{order['completed_tasks']}/"
            f"{order['total_tasks']} tasks"
        )

    print("\n===== FINAL ROBOT STATE =====")

    for key, value in (
        report["final_robot_state"].items()
    ):

        print(f"{key}: {value}")

    print("\n===== FINAL INVENTORY =====")

    print_inventory(
        report["final_inventory"]
    )

    print("\n===== EVENT SUMMARY =====")

    print(
        "Total Events:",
        len(report["events"])
    )

    print(
        "Wall Clock Time:",
        report["wall_clock_ms"],
        "ms"
    )

    # 8. 예상 시간과 가상 실행 시간 비교
    print("\n===== TIME COMPARISON =====")

    predicted_time = report[
        "predicted_metrics"
    ]["total_completion_sec"]

    simulated_time = report[
        "summary"
    ]["total_execution_sec"]

    print(
        "Predicted Completion Time:",
        predicted_time,
        "sec"
    )

    print(
        "Simulated Execution Time:",
        simulated_time,
        "sec"
    )

    print(
        "Physical Execution Authorized:",
        report["execution_authorized"]
    )

    # 9. 결과 저장
    output_path = (
        BASE_DIR
        / "data"
        / f"dynamic_results_{args.scenario}.json"
    )

    with output_path.open(
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            report,

            file,

            indent=2,

            ensure_ascii=False
        )

    print(f"\nSaved to: {output_path}")


if __name__ == "__main__":
    main()
