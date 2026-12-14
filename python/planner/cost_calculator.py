
from schemas.task import RobotTask


class CostCalculator:

    PROCESSING_TIMES = {
        "cup_S": 8.0,
        "cup_Tall": 8.0,
        "cup_Venti": 8.0,
        "straw": 10.0
    }

    ITEM_SWITCH_COST = 2.0
    TRAY_SWITCH_COST = 1.0

    def estimate_order_time(self, tasks: list[RobotTask]):

        elapsed_time = 0.0
        previous_task = None

        for task in tasks:

            if previous_task is not None:

                if previous_task.object_id != task.object_id:
                    elapsed_time += self.ITEM_SWITCH_COST

                if previous_task.target != task.target:
                    elapsed_time += self.TRAY_SWITCH_COST

            elapsed_time += self.PROCESSING_TIMES[
                task.object_id
            ]

            previous_task = task

        return round(elapsed_time, 2)

    def evaluate(
        self,
        tasks: list[RobotTask],
        initial_waiting_times=None
    ):

        if initial_waiting_times is None:
            initial_waiting_times = {}

        elapsed_time = 0.0
        item_switches = 0
        tray_switches = 0

        previous_task = None
        order_completion_times = {}

        for task in tasks:

            if previous_task is not None:

                # 물체 유형 전환 비용
                if previous_task.object_id != task.object_id:

                    item_switches += 1
                    elapsed_time += self.ITEM_SWITCH_COST

                # 트레이 전환 비용
                if previous_task.target != task.target:

                    tray_switches += 1
                    elapsed_time += self.TRAY_SWITCH_COST

            # 개별 작업 시간
            elapsed_time += self.PROCESSING_TIMES[
                task.object_id
            ]

            # 주문별 마지막 로봇 작업 완료 시점
            order_completion_times[
                str(task.order_uid)
            ] = round(elapsed_time, 2)

            previous_task = task

        # 기존 고객 대기 시간 반영
        customer_waiting_times = {
            order_uid: round(
                completion_time
                + initial_waiting_times.get(order_uid, 0.0),
                2
            )
            for order_uid, completion_time
            in order_completion_times.items()
        }

        waiting_values = list(
            customer_waiting_times.values()
        )

        average_waiting_time = (
            sum(waiting_values) / len(waiting_values)
            if waiting_values else 0.0
        )

        max_waiting_time = max(
            waiting_values,
            default=0.0
        )

        return {
            "total_tasks": len(tasks),

            "total_completion_sec": round(
                elapsed_time, 2
            ),

            "item_switches": item_switches,

            "tray_switches": tray_switches,

            "average_customer_wait_sec": round(
                average_waiting_time, 2
            ),

            "max_customer_wait_sec": round(
                max_waiting_time, 2
            ),

            "order_completion_times":
                order_completion_times,

            "customer_waiting_times":
                customer_waiting_times
        }
