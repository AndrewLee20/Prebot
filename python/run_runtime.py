
import argparse
import json
import time

from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid5, NAMESPACE_URL

from core.order_parser import OrderParser

from core.robot_state_manager import (
    RobotStateManager
)

from core.inventory_manager import (
    InventoryManager
)

from core.event_manager import (
    EventManager,
    RuntimeEvent
)

from core.runtime_manager import (
    RuntimeManager
)

from executor.simulated_executor import (
    SimulatedRobotExecutor
)

from planner.cost_calculator import (
    CostCalculator
)

from schemas.order import OrderPayload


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


def main():

    argument_parser = argparse.ArgumentParser()

    argument_parser.add_argument(

        "--strategy",

        choices=["fifo", "ai"],

        default="fifo"
    )

    args = argument_parser.parse_args()

    start_time = time.perf_counter()

    print("\n===== PREBOT RUNTIME =====")

    print(
        f"Scheduling Strategy: {args.strategy}"
    )

    print("Simulation Mode: True")

    # ==========================================
    # 1. 초기 주문 데이터 로드
    # ==========================================

    parser = OrderParser()

    orders = parser.load_orders(
        BASE_DIR / "data" / "orders.json"
    )

    orders.sort(
        key=lambda order: datetime.combine(
            order.orderDate,
            order.orderTime
        )
    )

    simulation_time = max(

        datetime.combine(
            order.orderDate,
            order.orderTime
        )

        for order in orders
    )

    order_001 = next(

        order

        for order in orders

        if order.orderId == 1
    )

    order_002 = next(

        order

        for order in orders

        if order.orderId == 2
    )

    order_003 = next(

        order

        for order in orders

        if order.orderId == 3
    )

    # ==========================================
    # 2. 로봇 및 재고 환경 로드
    # ==========================================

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

    # 대체 Venti 컵 부족 상황 생성
    inventory.stock["cup_Venti"] = 2

    initial_inventory = (
        inventory.get_snapshot()
    )

    print("\n===== INITIAL INVENTORY =====")

    print_inventory(
        initial_inventory
    )

    # ==========================================
    # 3. 가상 실패 시나리오 설정
    # ==========================================

    order_003_tasks = parser.parse_orders(
        [order_003]
    )

    failure_task = next(

        task

        for task in order_003_tasks

        if task.object_id == "cup_Venti"
    )

    failure_scenarios = {

        failure_task.task_id: [

            {
                "failure_type": "object_damaged",

                "duration_sec": 5.0,

                "object_consumed": True,

                "object_reusable": False,

                "message":
                    "Venti cup damaged and discarded."
            }
        ]
    }

    calculator = CostCalculator()

    executor = SimulatedRobotExecutor(

        calculator=calculator,

        failure_scenarios=failure_scenarios
    )

    # ==========================================
    # 4. Event Manager / Runtime Manager 생성
    # ==========================================

    event_manager = EventManager()

    runtime = RuntimeManager(

        robot_manager=robot_manager,

        inventory=inventory,

        executor=executor,

        event_manager=event_manager,

        strategy=args.strategy
    )

    # ==========================================
    # 5. 초기 주문 등록
    # ==========================================

    print("\n===== REGISTER INITIAL ORDERS =====")

    for order in orders:

        arrival_sec = (

            datetime.combine(
                order.orderDate,
                order.orderTime
            )

            - simulation_time

        ).total_seconds()

        runtime.register_order(
            order,
            arrival_sec
        )

    # ==========================================
    # 6. 신규 Order 006 생성
    # ==========================================

    new_order_time = (

        simulation_time

        + timedelta(seconds=50)
    )

    # 기존 Order 002의 메뉴 및 물품 규칙 재사용
    new_order_data = (
        order_002.model_dump(mode="json")
    )

    new_order_data.update({

        "orderUid": str(
            uuid5(
                NAMESPACE_URL,
                "prebot-runtime-demo-order-006"
            )
        ),

        "orderId": 6,

        "orderDate":
            new_order_time.date().isoformat(),

        "orderTime":
            new_order_time.time().isoformat(
                timespec="seconds"
            )
    })

    new_order = OrderPayload.model_validate(
        new_order_data
    )

    # ==========================================
    # 7. Runtime 이벤트 등록
    # ==========================================

    print("\n===== REGISTER RUNTIME EVENTS =====")

    restock_event = RuntimeEvent(

        event_id="evt_restock_001",

        event_type="inventory_restocked",

        at_sec=40.0,

        payload={
            "object_id": "cup_Venti",
            "quantity": 1
        }
    )

    new_order_event = RuntimeEvent(

        event_id="evt_new_order_006",

        event_type="order_received",

        at_sec=50.0,

        payload={
            "order":
                new_order.model_dump(mode="json")
        }
    )

    release_event = RuntimeEvent(

        event_id="evt_release_tray_001",

        event_type="tray_released",

        at_sec=60.0,

        payload={

            "order_uid":
                str(order_001.orderUid),

            "tray_id": "tray_001"
        }
    )

    for event in [

        restock_event,

        new_order_event,

        release_event
    ]:

        event_manager.submit(
            event
        )

        print(
            f"{event.at_sec:>6.1f}s | "
            f"{event.event_type} | "
            f"{event.event_id}"
        )

    # 동일 이벤트를 다시 등록해
    # 중복 재고 보충 방지 확인
    duplicate_accepted = (
        event_manager.submit(
            restock_event
        )
    )

    print(
        "Duplicate Restock Event Accepted:",
        duplicate_accepted
    )

    # ==========================================
    # 8. Runtime 실행
    # ==========================================

    print("\n===== RUNTIME EXECUTION =====")

    report = runtime.run()

    report["initial_inventory"] = (
        initial_inventory
    )

    report["duplicate_event_accepted"] = (
        duplicate_accepted
    )

    report["wall_clock_ms"] = round(

        (
            time.perf_counter()
            - start_time
        ) * 1000,

        2
    )

    # ==========================================
    # 9. 실행 결과 출력
    # ==========================================

    print("\n===== RUNTIME SUMMARY =====")

    print(
        f"Status: {report['status']}"
    )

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

            f"{order['total_tasks']} tasks | "

            f"Wait: {order['customer_wait_sec']} sec"
        )

    print("\n===== EVENT PROCESSING =====")

    for event in report[
        "external_event_history"
    ]:

        print(

            f"{event['event_type']} | "

            f"Occurred: "
            f"{event['occurred_at_sec']}s | "

            f"Processed: "
            f"{event['processed_at_sec']}s | "

            f"{event['status']}"
        )

    print("\n===== FINAL TRAY STATE =====")

    for tray_id, order_uid in (
        report["tray_owners"].items()
    ):

        order = runtime.orders[
            order_uid
        ]

        print(
            f"{tray_id} | "
            f"Order {order.orderId:03d}"
        )

    print(
        "Free Trays:",
        report["free_trays"]
    )

    print("\n===== FINAL INVENTORY =====")

    print_inventory(
        report["inventory"]
    )

    print("\n===== FINAL ROBOT STATE =====")

    for key, value in report[
        "robot_state"
    ].items():

        print(f"{key}: {value}")

    print(
        "\nPhysical Execution Authorized:",

        report["execution_authorized"]
    )

    print(
        "Wall Clock Time:",
        report["wall_clock_ms"],
        "ms"
    )

    # ==========================================
    # 10. 실행 결과 저장
    # ==========================================

    output_path = (

        BASE_DIR

        / "data"

        / f"runtime_results_{args.strategy}.json"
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

    print(
        f"\nSaved to: {output_path}"
    )


if __name__ == "__main__":

    main()
