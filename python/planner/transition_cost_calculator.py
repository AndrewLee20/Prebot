
from planner.cost_calculator import CostCalculator


class TransitionAwareCostCalculator(CostCalculator):

    def __init__(self):

        super().__init__()

        self.previous_task = None

    def set_previous_task(self, task):

        self.previous_task = (
            task.model_copy(deep=True)
            if task is not None
            else None
        )

    def get_initial_transition(self, tasks):

        if not tasks or self.previous_task is None:

            return {
                "cost_sec": 0.0,
                "item_switches": 0,
                "tray_switches": 0
            }

        first_task = tasks[0]

        item_switches = int(
            self.previous_task.object_id
            != first_task.object_id
        )

        tray_switches = int(
            self.previous_task.target
            != first_task.target
        )

        cost = (
            item_switches * self.ITEM_SWITCH_COST
            + tray_switches * self.TRAY_SWITCH_COST
        )

        return {
            "cost_sec": cost,
            "item_switches": item_switches,
            "tray_switches": tray_switches
        }

    def evaluate(
        self,
        tasks,
        initial_waiting_times=None
    ):

        metrics = super().evaluate(
            tasks,
            initial_waiting_times
        )

        transition = self.get_initial_transition(
            tasks
        )

        cost = transition["cost_sec"]

        metrics["initial_transition_sec"] = cost

        metrics["total_completion_sec"] = round(
            metrics["total_completion_sec"] + cost,
            2
        )

        metrics["item_switches"] += (
            transition["item_switches"]
        )

        metrics["tray_switches"] += (
            transition["tray_switches"]
        )

        for key in (
            "order_completion_times",
            "customer_waiting_times"
        ):

            metrics[key] = {
                order_uid: round(value + cost, 2)

                for order_uid, value
                in metrics[key].items()
            }

        waiting_times = list(
            metrics["customer_waiting_times"].values()
        )

        if waiting_times:

            metrics["average_customer_wait_sec"] = (
                round(
                    sum(waiting_times)
                    / len(waiting_times),
                    2
                )
            )

            metrics["max_customer_wait_sec"] = (
                max(waiting_times)
            )

        return metrics
