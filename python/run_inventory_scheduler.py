
import json
import time

from datetime import datetime
from pathlib import Path

from core.order_parser import OrderParser

from core.robot_state_manager import (
    RobotStateManager
)

from core.inventory_manager import (
    InventoryManager
)

from planner.baseline_planner import (
    BaselinePlanner
)

from planner.cost_calculator import (
    CostCalculator
)

from planner.llm_planner import (
    LLMTaskPlanner
)

from planner.strategy_selector import (
    StrategySelector
)


BASE_DIR = Path(__file__).resolve().parent


def save_result(result):

    output_path = (
        BASE_DIR
        / "data"
        / "inventory_scheduler_results.json"
    )

    with output_path.open(
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            result,
            file,
            indent=2,
            ensure_ascii=False
        )

    print(f"\nSaved to: {output_path}")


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

    start_time = time.perf_counter()

    parser = OrderParser()
    calculator = CostCalculator()
    baseline = BaselinePlanner(calculator)

    # 1. 로봇 상태 및 재고 로드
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

    initial_inventory = inventory.get_snapshot()

    print("\n===== PREBOT INVENTORY SCHEDULER =====")

    print("\n===== ROBOT STATE =====")

    for key, value in (
        robot_manager.get_snapshot().items()
    ):

        print(f"{key}: {value}")

    print("\n===== INITIAL INVENTORY =====")

    print_inventory(initial_inventory)

    result = {
        "robot_state":
            robot_manager.get_snapshot(),

        "initial_inventory":
            initial_inventory,

        "ready_orders": [],

        "blocked_orders": [],

        "llm_metadata": None,

        "candidates": {},

        "selection": None,

        "selected_tasks": [],

        "execution_authorized": False
    }

    # 2. 로봇 상태 검증
    can_schedule, reason = (
        robot_manager.can_schedule()
    )

    print("\n===== ROBOT READINESS =====")

    print(f"Can Schedule: {can_schedule}")
    print(f"Reason: {reason}")

    if not can_schedule:

        result["status"] = "robot_unavailable"

        result["reason"] = reason

        result["inventory"] = (
            inventory.get_snapshot()
        )

        save_result(result)

        return

    # 3. 주문 및 로봇 작업 생성
    orders = parser.load_orders(
        BASE_DIR / "data" / "orders.json"
    )

    orders.sort(
        key=lambda order: datetime.combine(
            order.orderDate,
            order.orderTime
        )
    )

    tasks = parser.parse_orders(orders)

    print("\n===== ORDER INFORMATION =====")

    print(f"Total Orders: {len(orders)}")
    print(f"Total Robot Tasks: {len(tasks)}")

    if not tasks:

        result["status"] = "no_robot_tasks"

        result["inventory"] = (
            inventory.get_snapshot()
        )

        save_result(result)

        return

    # 4. 재고 및 트레이에 따른 주문 분류
    allocation = inventory.allocate_orders(
        tasks,
        robot_manager
    )

    ready_tasks = allocation["ready_tasks"]

    ready_orders = allocation["ready_orders"]

    blocked_orders = allocation["blocked_orders"]

    result["ready_orders"] = ready_orders

    result["blocked_orders"] = blocked_orders

    print("\n===== INVENTORY ALLOCATION =====")

    print(f"Ready Orders: {len(ready_orders)}")

    print(f"Blocked Orders: {len(blocked_orders)}")

    print(f"Ready Tasks: {len(ready_tasks)}")

    for order in ready_orders:

        print(
            f"READY | "
            f"Order {order['order_id']:03d} | "
            f"{order['requirements']}"
        )

    for order in blocked_orders:

        print(
            f"BLOCKED | "
            f"Order {order['order_id']:03d} | "
            f"{order['reason']} | "
            f"{order.get('details', {})}"
        )

        if "unavailable_trays" in order:

            print(
                "Unavailable Trays:",
                order["unavailable_trays"]
            )

    print("\n===== INVENTORY AFTER RESERVATION =====")

    print_inventory(
        inventory.get_snapshot()
    )

    if not ready_tasks:

        print(
            "\nNo orders can be scheduled."
        )

        result["status"] = "no_ready_orders"

        result["inventory"] = (
            inventory.get_snapshot()
        )

        save_result(result)

        return

    # 5. 처리 가능한 주문만 추출
    ready_uids = {
        task.order_uid
        for task in ready_tasks
    }

    schedulable_orders = [
        order
        for order in orders
        if order.orderUid in ready_uids
    ]

    simulation_time = max(
        datetime.combine(
            order.orderDate,
            order.orderTime
        )
        for order in orders
    )

    waiting_times = {
        str(order.orderUid): (
            simulation_time

            - datetime.combine(
                order.orderDate,
                order.orderTime
            )
        ).total_seconds()

        for order in schedulable_orders
    }

    # 6. FIFO / SJF 후보 생성
    candidates = {}

    for name, plan in (
        baseline.generate_candidates(
            ready_tasks
        ).items()
    ):

        candidates[name] = {
            "name": name,

            "reason":
                "Baseline scheduling strategy.",

            "tasks": plan
        }

    # 7. LLM 후보 생성
    print("\n===== LLM PLANNING =====")

    if len(schedulable_orders) == 1:

        print(
            "Only one ready order. "
            "Skipping OpenAI request."
        )

        result["llm_status"] = "skipped"

    else:

        try:

            llm_planner = LLMTaskPlanner(
                calculator
            )

            llm_result = (
                llm_planner.generate_candidates(
                    schedulable_orders,
                    ready_tasks,
                    waiting_times
                )
            )

            result["llm_metadata"] = {
                "model": llm_result["model"],

                "latency_ms":
                    llm_result["latency_ms"],

                "usage": llm_result["usage"]
            }

            result["llm_status"] = "success"

            candidates.update(
                llm_result["candidates"]
            )

            print(
                f"Model: {llm_result['model']}"
            )

            print(
                f"Latency: "
                f"{llm_result['latency_ms']} ms"
            )

            print(
                f"Usage: {llm_result['usage']}"
            )

            print(
                "Valid LLM Candidates:",
                len(llm_result["candidates"])
            )

        except Exception as error:

            result["llm_status"] = "failed"

            result["llm_error_type"] = (
                type(error).__name__
            )

            print(
                "LLM request failed:",
                type(error).__name__
            )

            print(
                "Continuing with baseline candidates."
            )

    # 8. 작업 계획별 평가
    print("\n===== STRATEGY COMPARISON =====")

    print(
        f"{'Strategy':<20}"
        f"{'Total Time':>12}"
        f"{'Avg Wait':>12}"
        f"{'Max Wait':>12}"
    )

    for candidate_id, candidate in (
        candidates.items()
    ):

        plan = candidate["tasks"]

        metrics = calculator.evaluate(
            plan,
            waiting_times
        )

        order_sequence = list(
            dict.fromkeys(
                task.order_id
                for task in plan
            )
        )

        result["candidates"][candidate_id] = {
            "name": candidate["name"],

            "reason": candidate["reason"],

            "order_sequence": order_sequence,

            "metrics": metrics,

            "tasks": [
                task.model_dump(mode="json")
                for task in plan
            ]
        }

        print(
            f"{candidate_id:<20}"
            f"{metrics['total_completion_sec']:>12.2f}"
            f"{metrics['average_customer_wait_sec']:>12.2f}"
            f"{metrics['max_customer_wait_sec']:>12.2f}"
        )

    # 9. 최종 전략 선택
    selector = StrategySelector(calculator)

    selection = selector.select(
        candidates,
        ready_tasks,
        waiting_times
    )

    result["selection"] = selection

    print("\n===== FINAL STRATEGY SELECTION =====")

    print(
        "Input Candidates:",
        selection["input_candidate_count"]
    )

    print(
        "Unique Candidates:",
        selection["unique_candidate_count"]
    )

    print(
        "Rejected Candidates:",
        selection["rejected_candidates"]
    )

    print(
        "Dominated Candidates:",
        selection["dominated_candidates"]
    )

    print(
        "Eligible Candidates:",
        selection["eligible_candidate_count"]
    )

    print(
        "Selection Method:",
        selection["selection_method"]
    )

    print(
        "JEV Called:",
        selection["jev_called"]
    )

    print(
        "Selected Candidate:",
        selection["selected_candidate"]
    )

    print(
        "Selected Sources:",
        selection["selected_sources"]
    )

    if selection["jev_result"] is not None:

        print(
            "JEV Result:",
            selection["jev_result"]
        )

    if selection["error_type"] is not None:

        print(
            "JEV Error:",
            selection["error_type"]
        )

    selected_id = selection[
        "selected_candidate"
    ]

    # 10. 최종 작업 계획 구성
    if selected_id is not None:

        selected_plan = candidates[
            selected_id
        ]["tasks"]

        result["selected_tasks"] = [
            task.model_dump(mode="json")
            for task in selected_plan
        ]

        order_sequence = list(
            dict.fromkeys(
                task.order_id
                for task in selected_plan
            )
        )

        print(
            "Final Order Sequence: "
            + " -> ".join(
                f"{order_id:03d}"
                for order_id in order_sequence
            )
        )

        print("\n===== FINAL TASK PLAN =====")

        for index, task in enumerate(
            selected_plan,
            start=1
        ):

            print(
                f"[{index:02d}] "
                f"Order {task.order_id:03d} | "
                f"{task.object_id:<12} | "
                f"{task.target}"
            )

        result["status"] = "plan_selected"

    else:

        print("No valid plan. Releasing reservations.")

        for order in ready_orders:

            inventory.release_order(
                order["order_uid"]
            )

        result["status"] = "plan_held"

    # 11. 재고 및 실행 상태 저장
    result["inventory"] = (
        inventory.get_snapshot()
    )

    result["planning_latency_ms"] = round(
        (
            time.perf_counter()
            - start_time
        ) * 1000,
        2
    )

    print("\n===== FINAL INVENTORY =====")

    print_inventory(result["inventory"])

    print(
        "\nExecution Authorized:",
        result["execution_authorized"]
    )

    print(
        "Planning Latency:",
        result["planning_latency_ms"],
        "ms"
    )

    # 12. 전체 결과 저장
    save_result(result)


if __name__ == "__main__":
    main()
