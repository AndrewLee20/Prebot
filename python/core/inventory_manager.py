
from collections import Counter, defaultdict

from schemas.robot_state import InventoryState


class InventoryManager:

    def __init__(self, inventory: InventoryState):

        self.stock = dict(inventory.stock)

        # 주문별 예약 재고
        self.reservations = {}

    def get_reserved(self):

        reserved = {
            object_id: 0
            for object_id in self.stock
        }

        for reservation in self.reservations.values():

            for object_id, quantity in (
                reservation.items()
            ):

                reserved[object_id] += quantity

        return reserved

    def get_available(self):

        reserved = self.get_reserved()

        return {
            object_id: (
                self.stock[object_id]
                - reserved[object_id]
            )
            for object_id in self.stock
        }

    def get_requirements(self, tasks):

        return dict(
            Counter(
                task.object_id
                for task in tasks
            )
        )

    def get_shortages(self, requirements):

        available = self.get_available()

        shortages = {}

        for object_id, quantity in (
            requirements.items()
        ):

            available_quantity = available.get(
                object_id,
                0
            )

            if quantity > available_quantity:

                shortages[object_id] = {
                    "required": quantity,
                    "available": available_quantity,
                    "missing": (
                        quantity
                        - available_quantity
                    )
                }

        return shortages

    def reserve_order(
        self,
        order_uid,
        tasks
    ):

        order_uid = str(order_uid)

        if not tasks:

            return False, {
                "reason": "Empty order tasks."
            }

        if any(
            str(task.order_uid) != order_uid
            for task in tasks
        ):

            return False, {
                "reason": "Mixed order tasks."
            }

        if any(
            task.status != "pending"
            for task in tasks
        ):

            return False, {
                "reason": "Non-pending tasks."
            }

        requirements = self.get_requirements(
            tasks
        )

        # 동일한 주문의 중복 예약 방지
        if order_uid in self.reservations:

            if (
                self.reservations[order_uid]
                == requirements
            ):

                return True, {}

            return False, {
                "reason": "Conflicting reservation."
            }

        shortages = self.get_shortages(
            requirements
        )

        if shortages:

            return False, shortages

        # 주문 전체 물품을 한 번에 예약
        self.reservations[order_uid] = (
            requirements.copy()
        )

        return True, {}

    def release_order(self, order_uid):

        order_uid = str(order_uid)

        return self.reservations.pop(
            order_uid,
            {}
        )

    def consume_reserved(
        self,
        order_uid,
        object_id,
        quantity=1
    ):

        order_uid = str(order_uid)

        if (
            type(quantity) is not int
            or quantity <= 0
        ):

            raise ValueError(
                "Quantity must be a positive integer."
            )

        if order_uid not in self.reservations:

            raise ValueError(
                "Order has no reservation."
            )

        if object_id not in self.stock:

            raise ValueError(
                "Unknown object ID."
            )

        reservation = self.reservations[
            order_uid
        ]

        reserved_quantity = reservation.get(
            object_id,
            0
        )

        if reserved_quantity < quantity:

            raise ValueError(
                "Insufficient reserved quantity."
            )

        if self.stock[object_id] < quantity:

            raise ValueError(
                "Insufficient physical stock."
            )

        # 실제 소비 확인 후 호출
        self.stock[object_id] -= quantity

        reservation[object_id] -= quantity

        if reservation[object_id] == 0:

            del reservation[object_id]

        if not reservation:

            del self.reservations[order_uid]

    def restock(
        self,
        object_id,
        quantity
    ):

        if object_id not in self.stock:

            raise ValueError(
                "Unknown object ID."
            )

        if (
            type(quantity) is not int
            or quantity <= 0
        ):

            raise ValueError(
                "Quantity must be a positive integer."
            )

        self.stock[object_id] += quantity

    def allocate_orders(
        self,
        tasks,
        robot_manager
    ):

        grouped_tasks = defaultdict(list)

        for task in tasks:

            grouped_tasks[task.order_uid].append(
                task
            )

        ready_tasks = []
        ready_orders = []
        blocked_orders = []

        # 입력은 주문 접수 시각 순으로 정렬된 상태
        for order_uid, order_tasks in (
            grouped_tasks.items()
        ):

            order_id = order_tasks[0].order_id

            targets = {
                task.target
                for task in order_tasks
            }

            unavailable_trays = sorted(
                target
                for target in targets
                if not robot_manager.is_tray_available(
                    target
                )
            )

            if unavailable_trays:

                blocked_orders.append({
                    "order_uid": str(order_uid),
                    "order_id": order_id,
                    "reason": "tray_unavailable",
                    "unavailable_trays":
                        unavailable_trays
                })

                continue

            success, details = self.reserve_order(
                order_uid,
                order_tasks
            )

            if not success:

                blocked_orders.append({
                    "order_uid": str(order_uid),
                    "order_id": order_id,

                    "reason": (
                        "reservation_error"
                        if "reason" in details
                        else "insufficient_inventory"
                    ),

                    "details": details
                })

                continue

            ready_tasks.extend(order_tasks)

            ready_orders.append({
                "order_uid": str(order_uid),
                "order_id": order_id,
                "requirements":
                    self.get_requirements(
                        order_tasks
                    )
            })

        return {
            "ready_tasks": ready_tasks,
            "ready_orders": ready_orders,
            "blocked_orders": blocked_orders
        }


    def reserve_replacement(
        self,
        order_uid,
        object_id,
        remaining_tasks
    ):

        order_uid = str(order_uid)

        if object_id not in self.stock:

            return False, "Unknown object ID."

        if not remaining_tasks:

            return False, "No remaining tasks."

        if any(
            str(task.order_uid) != order_uid
            or task.status not in ("pending", "failed")
            for task in remaining_tasks
        ):

            return False, "Invalid remaining tasks."

        task_ids = [
            task.task_id
            for task in remaining_tasks
        ]

        if len(task_ids) != len(set(task_ids)):

            return False, "Duplicate remaining tasks."

        requirements = self.get_requirements(
            remaining_tasks
        )

        reservation = self.reservations.get(
            order_uid,
            {}
        )

        # 현재 남아 있는 작업과 예약 재고 비교
        deficits = {}

        for key in self.stock:

            difference = (
                requirements.get(key, 0)
                - reservation.get(key, 0)
            )

            if difference != 0:

                deficits[key] = difference

        # 해당 물품 하나만 부족한 상황에서 허용
        if deficits != {object_id: 1}:

            return (
                False,
                "Unexpected reservation mismatch."
            )

        available = self.get_available()

        if available[object_id] < 1:

            return (
                False,
                "Replacement object unavailable."
            )

        # 대체 물품 한 개를 추가 예약
        reservation = self.reservations.setdefault(
            order_uid,
            {}
        )

        reservation[object_id] = (
            reservation.get(object_id, 0) + 1
        )

        return True, "Replacement object reserved."


    def get_snapshot(self):

        return {
            "stock": self.stock.copy(),

            "reserved": self.get_reserved(),

            "available": self.get_available(),

            "reservations": {
                order_uid: reservation.copy()

                for order_uid, reservation
                in self.reservations.items()
            }
        }
