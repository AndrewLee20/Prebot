
import json

from datetime import datetime
from pathlib import Path

from core.order_parser import OrderParser
from planner.baseline_planner import BaselinePlanner
from planner.cost_calculator import CostCalculator
from planner.llm_planner import LLMTaskPlanner


BASE_DIR = Path(__file__).resolve().parent


def main():

    parser = OrderParser()
    calculator = CostCalculator()

    baseline = BaselinePlanner(calculator)

    # 1. 주문 및 작업 생성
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

    if not tasks:
        print("No robot tasks.")
        return

    robot_uids = {
        task.order_uid for task in tasks
    }

    robot_orders = [
        order for order in orders
        if order.orderUid in robot_uids
    ]

    # 2. 초기 고객 대기 시간 계산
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
        for order in robot_orders
    }

    print("\n===== PREBOT LLM PLANNER =====")

    print(f"Total Orders: {len(orders)}")
    print(f"Robot Orders: {len(robot_orders)}")
    print(f"Total Tasks: {len(tasks)}")

    # 3. FIFO / SJF 생성
    candidates = {}

    for name, plan in (
        baseline.generate_candidates(tasks).items()
    ):

        candidates[name] = {
            "name": name,
            "reason": "Baseline scheduling strategy.",
            "tasks": plan
        }

    # 4. LLM 후보 생성
    print("\n===== OPENAI LLM REQUEST =====")

    llm_metadata = None

    try:

        llm_planner = LLMTaskPlanner(calculator)

        llm_result = llm_planner.generate_candidates(
            robot_orders,
            tasks,
            waiting_times
        )

        llm_metadata = {
            "model": llm_result["model"],
            "latency_ms": llm_result["latency_ms"],
            "usage": llm_result["usage"]
        }

        print(f"Model: {llm_result['model']}")

        print(
            f"Latency: "
            f"{llm_result['latency_ms']} ms"
        )

        print(f"Usage: {llm_result['usage']}")

        print(
            "Valid LLM Candidates: "
            f"{len(llm_result['candidates'])}"
        )

        candidates.update(
            llm_result["candidates"]
        )

    except Exception as error:

        print(
            "LLM request failed: "
            f"{type(error).__name__}"
        )

        print(
            "Continuing with baseline candidates."
        )

    # 5. 작업 계획별 비용 계산
    results = {}

    print("\n===== PLAN EVALUATION =====")

    for candidate_id, candidate in candidates.items():

        plan = candidate["tasks"]

        metrics = calculator.evaluate(
            plan,
            waiting_times
        )

        order_sequence = list(
            dict.fromkeys(
                task.order_id for task in plan
            )
        )

        results[candidate_id] = {
            "name": candidate["name"],

            "reason": candidate["reason"],

            "order_sequence": order_sequence,

            "metrics": metrics,

            "tasks": [
                task.model_dump(mode="json")
                for task in plan
            ]
        }

        print(f"\n--- {candidate_id.upper()} ---")

        print(
            "Order Sequence: "
            + " -> ".join(
                f"{order_id:03d}"
                for order_id in order_sequence
            )
        )

        print(f"Reason: {candidate['reason']}")

        print(
            "Total Time: "
            f"{metrics['total_completion_sec']} sec"
        )

        print(
            "Average Wait: "
            f"{metrics['average_customer_wait_sec']} sec"
        )

        print(
            "Maximum Wait: "
            f"{metrics['max_customer_wait_sec']} sec"
        )

    # 6. 전체 비교 결과
    print("\n===== STRATEGY COMPARISON =====")

    print(
        f"{'Strategy':<20}"
        f"{'Total Time':>12}"
        f"{'Avg Wait':>12}"
        f"{'Max Wait':>12}"
    )

    for name, result in results.items():

        metrics = result["metrics"]

        print(
            f"{name:<20}"
            f"{metrics['total_completion_sec']:>12.2f}"
            f"{metrics['average_customer_wait_sec']:>12.2f}"
            f"{metrics['max_customer_wait_sec']:>12.2f}"
        )

    # 7. 결과 저장
    output_path = (
        BASE_DIR / "data" / "llm_results.json"
    )

    with output_path.open(
        "w", encoding="utf-8"
    ) as file:

        json.dump(
            {
                "llm_metadata": llm_metadata,
                "candidates": results
            },
            file,
            indent=2,
            ensure_ascii=False
        )

    print(f"\nSaved to: {output_path}")


if __name__ == "__main__":
    main()
