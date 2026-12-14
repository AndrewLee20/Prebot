
import json
from pathlib import Path

from schemas.order import OrderPayload
from schemas.task import RobotTask


class OrderParser:

    SUPPORTED_ITEMS = {"cup", "straw"}
    SUPPORTED_CUP_SIZES = {"S", "Tall", "Venti"}

    def load_orders(self, file_path):

        path = Path(file_path)

        with path.open("r", encoding="utf-8") as file:
            raw_orders = json.load(file)

        if not isinstance(raw_orders, list):
            raise ValueError(
                "Order data must be a list."
            )

        orders = [
            OrderPayload.model_validate(order)
            for order in raw_orders
        ]

        order_uids = [order.orderUid for order in orders]

        if len(order_uids) != len(set(order_uids)):
            raise ValueError("Duplicate order UID detected.")

        return orders

    def get_robot_supplies(self, order: OrderPayload):

        robot_supplies = []

        for supply in order.supplies:

            # 현재 로봇이 지원하지 않는 물품 제외
            if supply.item not in self.SUPPORTED_ITEMS:
                continue

            # 컵 사이즈 검증
            if supply.item == "cup":

                if supply.size not in self.SUPPORTED_CUP_SIZES:

                    raise ValueError(
                        f"Unsupported cup size: {supply.size} "
                        f"(Order {order.orderId})"
                    )

            robot_supplies.append(supply)

        return robot_supplies

    def parse_order(self, order: OrderPayload, target: str):

        tasks = []
        task_number = 1

        robot_supplies = self.get_robot_supplies(order)

        for supply in robot_supplies:

            for _ in range(supply.quantity):

                task = RobotTask(
                    task_id=(
                        f"{order.orderUid}_"
                        f"task{task_number:03d}"
                    ),
                    order_uid=order.orderUid,
                    order_id=order.orderId,
                    item=supply.item,
                    size=supply.size,
                    target=target
                )

                tasks.append(task)
                task_number += 1

        return tasks

    def parse_orders(self, orders: list[OrderPayload]):

        all_tasks = []
        tray_index = 1

        for order in orders:

            target = f"tray_{tray_index:03d}"

            tasks = self.parse_order(order, target)

            # 로봇 작업이 없는 주문은 트레이 할당 제외
            if not tasks:
                continue

            all_tasks.extend(tasks)
            tray_index += 1

        return all_tasks
