
from datetime import datetime, timedelta

from pathlib import Path

from uuid import uuid5, NAMESPACE_URL

from core.order_parser import OrderParser

from core.event_manager import (
    EventManager,
    RuntimeEvent
)

from core.robot_state_manager import (
    RobotStateManager
)

from core.inventory_manager import InventoryManager

from schemas.order import OrderPayload

from executor.simulated_executor import (
    SimulatedRobotExecutor
)


BASE_DIR = Path(__file__).resolve().parents[1]


SCENARIOS = (
    "normal",
    "long_first",
    "pick_failed",
    "object_damaged",
    "replacement_shortage",
    "dynamic_arrival",
    "unsafe_workspace"
)


def build_scenario(name):

    if name not in SCENARIOS:

        raise ValueError(
            f"Unknown scenario: {name}"
        )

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

    # 매 실행마다 주문 복사
    orders = [
        order.model_copy(deep=True)
        for order in orders
    ]

    orders_by_id = {
        order.orderId: order
        for order in orders
    }

    if not {1, 2, 3, 4, 5}.issubset(
        orders_by_id
    ):

        raise ValueError(
            "Original demo orders 1-5 are required."
        )

    # 최초 가상 실행 시각
    simulation_time = max(
        datetime.combine(
            order.orderDate,
            order.orderTime
        )

        for order in orders
    )

    # 대량 주문이 먼저 접수된 환경
    if name == "long_first":

        order_sequence = [4, 1, 2, 3, 5]

        for index, order_id in enumerate(
            order_sequence
        ):

            new_time = (
                simulation_time
                - timedelta(
                    seconds=(4 - index) * 60
                )
            )

            order = orders_by_id[order_id]

            order.orderDate = new_time.date()
            order.orderTime = new_time.time()

        orders.sort(
            key=lambda order: datetime.combine(
                order.orderDate,
                order.orderTime
            )
        )

    arrival_times = {
        str(order.orderUid): (
            datetime.combine(
                order.orderDate,
                order.orderTime
            )

            - simulation_time

        ).total_seconds()

        for order in orders
    }

    # 독립적인 로봇 및 재고 환경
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

    event_manager = EventManager()

    failure_scenarios = {}

    # 순서가 아닌 고정 Task ID를 기준으로
    # 실패를 발생시킴
    target_tasks = parser.parse_orders(
        [orders_by_id[3]]
    )

    failure_task = next(
        task
        for task in target_tasks
        if task.object_id == "cup_Venti"
    )

    if name == "pick_failed":

        failure_scenarios[
            failure_task.task_id
        ] = [{
            "failure_type": "pick_failed",

            "duration_sec": 3.0,

            "object_consumed": False,

            "object_reusable": True,

            "message": "Benchmark grasp failure."
        }]

    elif name in (
        "object_damaged",
        "replacement_shortage"
    ):

        failure_scenarios[
            failure_task.task_id
        ] = [{
            "failure_type": "object_damaged",

            "duration_sec": 5.0,

            "object_consumed": True,

            "object_reusable": False,

            "message": "Benchmark object damage."
        }]

    elif name == "unsafe_workspace":

        failure_scenarios[
            failure_task.task_id
        ] = [{
            "failure_type": "workspace_unsafe",

            "duration_sec": 1.0,

            "object_consumed": False,

            "object_reusable": False,

            "message": "Benchmark unsafe workspace."
        }]

    # 대체 재고 부족 및 이후 보충
    if name == "replacement_shortage":

        inventory.stock["cup_Venti"] = 2

        event_manager.submit(
            RuntimeEvent(
                event_id="benchmark_restock",

                event_type="inventory_restocked",

                at_sec=200.0,

                payload={
                    "object_id": "cup_Venti",
                    "quantity": 1
                }
            )
        )

    # 새로운 주문 접수
    if name == "dynamic_arrival":

        new_order_data = (
            orders_by_id[2].model_dump(
                mode="json"
            )
        )

        new_time = (
            simulation_time
            + timedelta(seconds=50)
        )

        new_order_data.update({
            "orderUid": str(
                uuid5(
                    NAMESPACE_URL,
                    "benchmark-order-006"
                )
            ),

            "orderId": 6,

            "orderDate":
                new_time.date().isoformat(),

            "orderTime":
                new_time.time().isoformat(
                    timespec="seconds"
                )
        })

        new_order = OrderPayload.model_validate(
            new_order_data
        )

        event_manager.submit(
            RuntimeEvent(
                event_id="benchmark_order_006",

                event_type="order_received",

                at_sec=50.0,

                payload={
                    "order":
                        new_order.model_dump(
                            mode="json"
                        )
                }
            )
        )

    executor = SimulatedRobotExecutor(
        failure_scenarios=failure_scenarios
    )

    return {
        "name": name,

        "orders": orders,

        "arrival_times": arrival_times,

        "robot_manager": robot_manager,

        "inventory": inventory,

        "event_manager": event_manager,

        "executor": executor,

        "failure_scenarios":
            failure_scenarios,

        "initial_inventory":
            inventory.get_snapshot()
    }
