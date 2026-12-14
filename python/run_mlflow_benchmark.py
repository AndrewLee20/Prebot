
import argparse
import io
import json
import csv

from datetime import datetime
from pathlib import Path
from contextlib import redirect_stdout

from evaluation.scenarios import SCENARIOS

from evaluation.benchmark_runner import (
    BenchmarkRunner
)

from evaluation.mlflow_tracker import (
    MLflowTracker
)


BASE_DIR = Path(__file__).resolve().parent


# ==============================================
# 1. 개별 실험 결과 출력
# ==============================================

def print_result(result, mlflow_info):

    metrics = result["metrics"]

    print(
        "Status:",
        metrics["status"]
    )

    print(
        "Runtime Version:",
        result.get(
            "runtime_version",
            "legacy_v1"
        )
    )

    print(
        "Completed Orders:",
        f"{metrics['completed_orders']}/"
        f"{metrics['total_orders']}"
    )

    print(
        "Average Wait:",
        metrics["average_customer_wait_sec"]
    )

    print(
        "Maximum Wait:",
        metrics["max_customer_wait_sec"]
    )

    print(
        "Robot Busy Time:",
        metrics["robot_busy_sec"]
    )

    print(
        "AI Latency:",
        metrics["total_ai_latency_ms"],
        "ms"
    )

    print(
        "LLM Calls:",
        metrics["llm_calls"]
    )

    print(
        "JEV Calls:",
        metrics["jev_total_calls"]
    )

    print(
        "LLM Tokens:",
        metrics["llm_total_tokens"]
    )

    print(
        "JEV Tokens:",
        metrics["jev_total_tokens"]
    )

    print(
        "Plan Cache Hits:",
        metrics.get(
            "plan_cache_hits", 0
        )
    )

    print(
        "Fresh Planning Rounds:",
        metrics.get(
            "fresh_planning_rounds"
        )
    )

    print(
        "Plan Cache Invalidations:",
        metrics.get(
            "plan_cache_invalidations", 0
        )
    )

    print(
        "Plan Cache Hit Rate:",
        metrics.get(
            "plan_cache_hit_rate"
        )
    )

    print(
        "Inventory Consistent:",
        metrics["inventory_consistent"]
    )

    print(
        "Duplicate Completions:",
        metrics["duplicate_completions"]
    )

    print(
        "MLflow Run:",
        mlflow_info["run_name"]
    )

    print(
        "Run ID:",
        mlflow_info["run_id"]
    )


# ==============================================
# 2. 벤치마크 결과 저장
# ==============================================

def save_results(results, batch_id):

    output_dir = (
        BASE_DIR
        / "data"
        / "benchmarks"
    )

    output_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    json_path = (
        output_dir
        / f"mlflow_benchmark_{batch_id}.json"
    )

    csv_path = (
        output_dir
        / f"mlflow_benchmark_{batch_id}.csv"
    )

    # 전체 실험 보고서 저장
    with json_path.open(
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            results,
            file,
            indent=2,
            ensure_ascii=False
        )

    # CSV에는 요약 성능 지표만 저장
    rows = []

    for result in results:

        rows.append({
            "scenario":
                result["scenario"],

            "strategy":
                result["strategy"],

            "runtime_version":
                result.get(
                    "runtime_version",
                    "legacy_v1"
                ),

            "repeat":
                result["repeat"],

            "mlflow_run_id":
                result["mlflow"]["run_id"],

            **result["metrics"]
        })

    if rows:

        fieldnames = list(
            dict.fromkeys(
                key
                for row in rows
                for key in row
            )
        )

        with csv_path.open(
            "w",
            encoding="utf-8-sig",
            newline=""
        ) as file:

            writer = csv.DictWriter(
                file,
                fieldnames=fieldnames
            )

            writer.writeheader()

            writer.writerows(rows)

    print("\nJSON Saved:", json_path)

    print("CSV Saved:", csv_path)


# ==============================================
# 3. 기존 실험 결과 MLflow 등록
# ==============================================

def import_existing_results(
    file_path,
    tracker,
    batch_id
):

    path = Path(file_path)

    with path.open(
        "r",
        encoding="utf-8"
    ) as file:

        results = json.load(file)

    if not isinstance(results, list):

        raise ValueError(
            "Benchmark JSON must contain a list."
        )

    print("\n===== IMPORT EXISTING BENCHMARK =====")

    print("Source:", path)

    print("Total Runs:", len(results))

    for index, result in enumerate(
        results,
        start=1
    ):

        repeat = result.get(
            "repeat", 1
        )

        print(
            f"\n[{index}/{len(results)}] "
            f"{result['scenario']} | "
            f"{result['strategy']}"
        )

        mlflow_info = tracker.log_result(
            result=result,
            repeat=repeat,
            batch_id=batch_id
        )

        result["repeat"] = repeat

        result["mlflow"] = mlflow_info

        print_result(
            result,
            mlflow_info
        )

    return results


# ==============================================
# 4. 새로운 벤치마크 실행
# ==============================================

def run_new_benchmark(
    args,
    tracker,
    batch_id
):

    runner = BenchmarkRunner(
        optimized=args.optimized
    )

    results = []

    total_runs = (
        len(args.scenarios)
        * len(args.strategies)
        * args.repeat
    )

    current_run = 0

    print("\n===== MLFLOW BENCHMARK =====")

    print(
        "Runtime Version:",
        runner.runtime_version
    )

    print(
        "Scenarios:",
        args.scenarios
    )

    print(
        "Strategies:",
        args.strategies
    )

    print(
        "Repeat:",
        args.repeat
    )

    print(
        "Total Runs:",
        total_runs
    )

    print(
        "Optimization Enabled:",
        args.optimized
    )

    for scenario in args.scenarios:

        for repeat in range(
            1,
            args.repeat + 1
        ):

            for strategy in args.strategies:

                current_run += 1

                print(
                    f"\n[{current_run}/{total_runs}] "
                    f"{scenario} | "
                    f"{strategy} | "
                    f"repeat={repeat}"
                )

                if args.verbose:

                    result = runner.run_one(
                        scenario,
                        strategy
                    )

                else:

                    with redirect_stdout(
                        io.StringIO()
                    ):

                        result = runner.run_one(
                            scenario,
                            strategy
                        )

                mlflow_info = tracker.log_result(
                    result=result,
                    repeat=repeat,
                    batch_id=batch_id
                )

                result["repeat"] = repeat

                result["mlflow"] = mlflow_info

                results.append(result)

                print_result(
                    result,
                    mlflow_info
                )

    return results


# ==============================================
# 5. 메인 실행
# ==============================================

def main():

    argument_parser = argparse.ArgumentParser()

    argument_parser.add_argument(
        "--tracking-uri",
        default="http://127.0.0.1:5000"
    )

    argument_parser.add_argument(
        "--experiment",
        default="Prebot-Scheduling-Benchmark"
    )

    argument_parser.add_argument(
        "--import-json",
        default=None
    )

    argument_parser.add_argument(
        "--scenarios",
        nargs="+",
        choices=SCENARIOS,
        default=list(SCENARIOS)
    )

    argument_parser.add_argument(
        "--strategies",
        nargs="+",
        choices=[
            "fifo",
            "sjf",
            "ai"
        ],
        default=[
            "fifo",
            "sjf"
        ]
    )

    argument_parser.add_argument(
        "--repeat",
        type=int,
        default=1
    )

    argument_parser.add_argument(
        "--verbose",
        action="store_true"
    )

    # 최적화 Runtime 사용 옵션
    argument_parser.add_argument(
        "--optimized",
        action="store_true",
        help="Enable optimized AI replanning"
    )

    args = argument_parser.parse_args()

    if args.repeat < 1:

        raise ValueError(
            "Repeat must be at least one."
        )

    batch_id = datetime.now().strftime(
        "%Y%m%d_%H%M%S_%f"
    )

    tracker = MLflowTracker(
        tracking_uri=args.tracking_uri,
        experiment_name=args.experiment
    )

    print("\n===== PREBOT MLFLOW TRACKING =====")

    print(
        "Tracking URI:",
        args.tracking_uri
    )

    print(
        "Experiment:",
        args.experiment
    )

    print(
        "Experiment ID:",
        tracker.experiment.experiment_id
    )

    print(
        "Batch ID:",
        batch_id
    )

    if args.import_json:

        results = import_existing_results(
            file_path=args.import_json,
            tracker=tracker,
            batch_id=batch_id
        )

    else:

        results = run_new_benchmark(
            args=args,
            tracker=tracker,
            batch_id=batch_id
        )

    save_results(
        results,
        batch_id
    )

    print("\n===== MLFLOW SUMMARY =====")

    print(
        "Logged Runs:",
        len(results)
    )

    print(
        "Tracking UI:",
        args.tracking_uri
    )


if __name__ == "__main__":

    main()
