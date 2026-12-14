
from collections import defaultdict

from schemas.task import RobotTask
from planner.cost_calculator import CostCalculator


class BaselinePlanner:

    def __init__(self, calculator=None):

        self.calculator = (
            calculator
            if calculator is not None
            else CostCalculator()
        )

    def group_by_order(self, tasks: list[RobotTask]):

        grouped_tasks = defaultdict(list)

        for task in tasks:
            grouped_tasks[task.order_uid].append(task)

        return dict(grouped_tasks)

    def fifo(self, tasks: list[RobotTask]):

        grouped_tasks = self.group_by_order(tasks)

        plan = []

        # 먼저 접수된 주문부터 처리
        for order_tasks in grouped_tasks.values():
            plan.extend(order_tasks)

        return plan

    def sjf(self, tasks: list[RobotTask]):

        grouped_tasks = self.group_by_order(tasks)

        # 예상 작업 시간이 짧은 주문부터 정렬
        sorted_orders = sorted(
            grouped_tasks.values(),
            key=lambda order_tasks:
                self.calculator.estimate_order_time(
                    order_tasks
                )
        )

        plan = []

        for order_tasks in sorted_orders:
            plan.extend(order_tasks)

        return plan

    def generate_candidates(
        self,
        tasks: list[RobotTask]
    ):

        return {
            "fifo": self.fifo(tasks),
            "sjf": self.sjf(tasks)
        }
