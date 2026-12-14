
import json

from datetime import datetime
from pathlib import Path

from core.order_parser import OrderParser
from planner.baseline_planner import BaselinePlanner
from planner.cost_calculator import CostCalculator


BASE_DIR = Path(__file__).resolve().parent


def main():

    parser = OrderParser()
    calculator = CostCalculator()
    planner = BaselinePlanner(calculator)

    # 1. 주문 데이터 로드
    orders = parser.load_orders(
        BASE_DIR / "data" / "orders.json"
    )

    # 접수 시각 기준 정렬
    orders.sort(
        key=lambda order: datetime.combine(
            order.orderDate,
            order.orderTime
        )
    )

    # 2. 로봇 작업 생성
    tasks = parser.parse_orders(orders)

    grouped_tasks = planner.group_by_order(tasks)

    robot_orders = [
        order for order in orders
        if order.orderUid in grouped_tasks
    ]

    print("\n===== PREBOT SCHEDULER =====")

    print(f"Total Orders: {len(orders)}")
    print(f"Robot Orders: {len(robot_orders)}")
    print(f"Total Tasks: {len(tasks)}")

    if not tasks:
        print("No robot tasks to schedule.")
        return

    # 3. 시뮬레이션 시작 시각 설정
    simulation_time = max(
        datetime.combine(
            order.orderDate,
            order.orderTime
        )
        for order in orders
    )

    # 4. 주문별 초기 대기 시간 계산
    initial_waiting_times = {
        str(order.orderUid): (
            simulation_time
            - datetime.combine(
                order.orderDate,
                order.orderTime
            )
        ).total_seconds()
        for order in robot_orders
    }

    # 5. 주문별 예상 작업 시간 확인
    print("\n===== ORDER INFORMATION =====")

    for order in robot_orders:

        order_tasks = grouped_tasks[order.orderUid]

        estimated_time = calculator.estimate_order_time(
            order_tasks
        )

        waiting_time = initial_waiting_times[
            str(order.orderUid)
        ]

        print(
            f"Order {order.orderId:03d} | "
            f"Tasks: {len(order_tasks)} | "
            f"Estimated Time: {estimated_time:.1f}s | "
            f"Initial Wait: {waiting_time:.1f}s"
        )

    # 6. 작업 계획 생성
    candidates = planner.generate_candidates(tasks)

    results = {}

    # 7. 전략별 성능 평가
    for strategy, plan in candidates.items():

        metrics = calculator.evaluate(
            plan,
            initial_waiting_times
        )

        order_sequence = list(
            dict.fromkeys(
                task.order_id for task in plan
            )
        )

        results[strategy] = {
            "order_sequence": order_sequence,
            "metrics": metrics,
            "tasks": [
                task.model_dump(mode="json")
                for task in plan
            ]
        }

        print(f"\n===== {strategy.upper()} =====")

        print(
            "Order Sequence: "
            + " -> ".join(
                f"{order_id:03d}"
                for order_id in order_sequence
            )
        )

        for key in [
            "total_tasks",
            "total_completion_sec",
            "item_switches",
            "tray_switches",
            "average_customer_wait_sec",
            "max_customer_wait_sec"
        ]:

            print(f"{key}: {metrics[key]}")

        print("\nTask Sequence:")

        for index, task in enumerate(plan, start=1):

            print(
                f"[{index:02d}] "
                f"Order {task.order_id:03d} | "
                f"{task.object_id:<12} | "
                f"{task.target}"
            )

        print("\nOrder Completion:")

        for order in robot_orders:

            order_uid = str(order.orderUid)

            completion_time = metrics[
                "order_completion_times"
            ][order_uid]

            waiting_time = metrics[
                "customer_waiting_times"
            ][order_uid]

            print(
                f"Order {order.orderId:03d} | "
                f"Completion: {completion_time:.1f}s | "
                f"Total Wait: {waiting_time:.1f}s"
            )

    # 8. 전략별 결과 저장
    output_path = (
        BASE_DIR / "data" / "strategy_results.json"
    )

    with output_path.open(
        "w", encoding="utf-8"
    ) as file:

        json.dump(
            results,
            file,
            indent=2,
            ensure_ascii=False
        )

    # 9. 전체 전략 비교
    print("\n===== STRATEGY COMPARISON =====")

    print(
        f"{'Strategy':<15}"
        f"{'Total Time':>12}"
        f"{'Avg Wait':>12}"
        f"{'Max Wait':>12}"
    )

    for strategy, result in results.items():

        metrics = result["metrics"]

        print(
            f"{strategy:<15}"
            f"{metrics['total_completion_sec']:>12.2f}"
            f"{metrics['average_customer_wait_sec']:>12.2f}"
            f"{metrics['max_customer_wait_sec']:>12.2f}"
        )

    print(f"\nSaved to: {output_path}")


if __name__ == "__main__":
    main()
