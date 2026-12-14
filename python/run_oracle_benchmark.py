
import argparse
import io
import json

from pathlib import Path
from datetime import datetime
from contextlib import redirect_stdout

from planner.oracle_planner import (
    OraclePlanner
)

from planner.baseline_planner import (
    BaselinePlanner
)

from planner.transition_cost_calculator import (
    TransitionAwareCostCalculator
)

from evaluation.scenarios import (
    build_scenario
)

from evaluation.benchmark_runner import (
    BenchmarkRuntime
)


# ==============================================
# 1. 기존 AI 벤치마크 결과 읽기
# ==============================================

def load_ai_runs(paths):

    ai_runs = {}

    for path in paths:

        data = json.loads(
            Path(path).read_text(
                encoding="utf-8"
            )
        )

        results = (

            data

            if isinstance(data, list)

            else data["results"]
        )

        for result in results:

            if result["strategy"] != "ai":

                continue

            report = result["report"]

            if report["status"] != "completed":

                continue

            if not report["planning_history"]:

                continue

            # 같은 시나리오가 있다면
            # 나중에 지정한 성공 실험 사용
            ai_runs[result["scenario"]] = {

                "source_file": str(path),

                "planning_record":
                    report["planning_history"][0],

                "metrics":
                    result["metrics"]
            }

    return ai_runs


# ==============================================
# 2. 최초 주문 계획 환경 생성
# ==============================================

def build_snapshot(scenario_name):

    scenario = build_scenario(
        scenario_name
    )

    runtime = BenchmarkRuntime(

        robot_manager=
            scenario["robot_manager"],

        inventory=
            scenario["inventory"],

        executor=
            scenario["executor"],

        event_manager=
            scenario["event_manager"],

        strategy="fifo"
    )

    with redirect_stdout(
        io.StringIO()
    ):

        for order in scenario["orders"]:

            runtime.register_order(

                order,

                scenario["arrival_times"][
                    str(order.orderUid)
                ]
            )

        if not runtime.process_events():

            raise RuntimeError(
                "Initial event processing failed."
            )

        runtime.reactivate_held_orders()

        tasks = runtime.get_ready_candidates()

    waiting_times = {

        str(task.order_uid):

            runtime.elapsed_sec
            - runtime.arrival_times[
                str(task.order_uid)
            ]

        for task in tasks
    }

    return tasks, waiting_times


# ==============================================
# 3. 주문 순서에서 작업 계획 복원
# ==============================================

def restore_plan(tasks, sequence):

    groups = {}

    for task in tasks:

        groups.setdefault(

            task.order_id,

            []
        ).append(task)

    if (

        len(sequence) != len(groups)

        or len(sequence) != len(set(sequence))

        or set(sequence) != set(groups)
    ):

        raise ValueError(
            "Saved AI plan does not match "
            "the current Oracle snapshot."
        )

    return [

        task

        for order_id in sequence

        for task in groups[order_id]
    ]


# ==============================================
# 4. 개별 전략 출력
# ==============================================

def print_strategy(name, evaluation):

    print(f"\n--- {name.upper()} ---")

    print(

        "Order Sequence:",

        " -> ".join(

            str(order_id)

            for order_id
            in evaluation["order_sequence"]
        )
    )

    metrics = evaluation["metrics"]

    print(
        "Average Wait:",
        metrics["average_customer_wait_sec"]
    )

    print(
        "Maximum Wait:",
        metrics["max_customer_wait_sec"]
    )

    print(
        "Total Completion:",
        metrics["total_completion_sec"]
    )

    print(
        "Pareto Optimal:",
        evaluation["is_pareto_optimal"]
    )

    print(
        "Dominating Candidates:",
        evaluation["dominating_candidate_count"]
    )

    print("Optimality Gaps:")

    for key, gap in (
        evaluation["optimality_gaps"].items()
    ):

        print(

            f"  {key}: "

            f"{gap['absolute_gap']} sec | "

            f"{gap['relative_gap_percent']}%"
        )


# ==============================================
# 5. Oracle 비교 실행
# ==============================================

def evaluate_scenario(
    scenario_name,
    ai_runs
):

    tasks, waiting_times = build_snapshot(
        scenario_name
    )

    calculator = (
        TransitionAwareCostCalculator()
    )

    baseline = BaselinePlanner(
        calculator
    )

    oracle = OraclePlanner(
        calculator
    )

    oracle_result = oracle.search(

        tasks=tasks,

        initial_waiting_times=
            waiting_times
    )

    print("\n" + "=" * 60)

    print("SCENARIO:", scenario_name)

    print("=" * 60)

    print(
        "Orders:",
        oracle_result["order_count"]
    )

    print(
        "Tasks:",
        oracle_result["task_count"]
    )

    print(
        "Theoretical Candidates:",
        oracle_result[
            "theoretical_candidate_count"
        ]
    )

    print(
        "Feasible Candidates:",
        oracle_result[
            "feasible_candidate_count"
        ]
    )

    print(
        "Rejected Candidates:",
        oracle_result[
            "rejected_candidate_count"
        ]
    )

    print(
        "Pareto Candidates:",
        oracle_result[
            "pareto_candidate_count"
        ]
    )

    print(
        "Oracle Search Latency:",
        oracle_result["search_latency_ms"],
        "ms"
    )

    print("\n===== IDEAL METRICS =====")

    for key, value in (
        oracle_result["ideal_metrics"].items()
    ):

        print(f"{key}: {value}")

    print("\n===== PARETO FRONTIER =====")

    for candidate in (
        oracle_result["pareto_frontier"]
    ):

        metrics = candidate["metrics"]

        print(

            candidate["order_sequence"],

            "| Avg:",
            metrics["average_customer_wait_sec"],

            "| Max:",
            metrics["max_customer_wait_sec"],

            "| Total:",
            metrics["total_completion_sec"]
        )

    # FIFO / SJF 계획
    plans = baseline.generate_candidates(
        tasks
    )

    ai_source = ai_runs.get(
        scenario_name
    )

    if ai_source is not None:

        record = ai_source[
            "planning_record"
        ]

        if record.get("plan_discarded"):

            raise ValueError(
                "Saved AI plan was discarded."
            )

        if abs(
            record["elapsed_sec"]
        ) > 1e-9:

            raise ValueError(
                "AI plan is not from the initial "
                "planning snapshot."
            )

        plans["ai"] = restore_plan(

            tasks,

            record["planned_order_sequence"]
        )

    else:

        print(
            "\nNo saved AI run for this scenario."
        )

    evaluations = {}

    for name, plan in plans.items():

        evaluation = oracle.evaluate_plan(

            plan=plan,

            original_tasks=tasks,

            oracle_result=oracle_result,

            initial_waiting_times=
                waiting_times
        )

        evaluations[name] = evaluation

        print_strategy(
            name,
            evaluation
        )

    # 저장된 AI 예측 비용과 현재 비용 모델 비교
    ai_prediction_consistent = None

    if ai_source is not None:

        selection = (

            ai_source["planning_record"]
            .get("selection")
            or {}
        )

        predicted = selection.get(
            "selected_metrics"
        )

        if predicted is not None:

            ai_prediction_consistent = all(

                abs(

                    predicted[key]

                    - evaluations["ai"]["metrics"][key]

                ) <= 1e-6

                for key in OraclePlanner.OBJECTIVES
            )

            print(

                "\nSaved AI Prediction Consistent:",

                ai_prediction_consistent
            )

    return {

        "scenario":
            scenario_name,

        "evaluation_scope":
            "initial_static_planning_snapshot",

        "planning_latency_in_cost":
            False,

        "execution_failures_in_cost":
            False,

        "ai_source":
            ai_source,

        "ai_prediction_consistent":
            ai_prediction_consistent,

        "oracle":
            oracle_result,

        "evaluations":
            evaluations
    }


# ==============================================
# 6. 결과 저장
# ==============================================

def save_results(results):

    output_dir = Path(
        "data/benchmarks"
    )

    output_dir.mkdir(

        parents=True,

        exist_ok=True
    )

    timestamp = datetime.now().strftime(
        "%Y%m%d_%H%M%S_%f"
    )

    path = output_dir / (
        f"oracle_benchmark_{timestamp}.json"
    )

    path.write_text(

        json.dumps(

            results,

            ensure_ascii=False,

            indent=2
        ),

        encoding="utf-8"
    )

    print("\nJSON Saved:", path.resolve())


# ==============================================
# 7. Main
# ==============================================

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(

        "--scenarios",

        nargs="+",

        default=[
            "normal",
            "long_first"
        ]
    )

    parser.add_argument(

        "--ai-results",

        nargs="*",

        default=[]
    )

    args = parser.parse_args()

    ai_runs = load_ai_runs(
        args.ai_results
    )

    results = []

    print("\n===== ORACLE BENCHMARK =====")

    print(
        "Maximum Orders:",
        OraclePlanner.MAX_ORDERS
    )

    print(
        "Evaluation:",
        "Initial static planning snapshot"
    )

    print(
        "External AI API Calls:",
        0
    )

    for scenario_name in args.scenarios:

        result = evaluate_scenario(

            scenario_name,

            ai_runs
        )

        results.append(result)

    save_results(results)

    print("\n===== ORACLE SUMMARY =====")

    print(
        "Evaluated Scenarios:",
        len(results)
    )

    print(
        "Physical Execution Authorized:",
        False
    )


if __name__ == "__main__":

    main()
