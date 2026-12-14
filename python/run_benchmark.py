
import argparse
import csv
import io
import json

from contextlib import redirect_stdout

from pathlib import Path

from datetime import datetime

from evaluation.scenarios import SCENARIOS

from evaluation.benchmark_runner import (
    BenchmarkRunner
)


BASE_DIR = Path(__file__).resolve().parent


def format_value(value):

    if value is None:

        return "-"

    if isinstance(value, float):

        return f"{value:.2f}"

    return str(value)


def print_comparison(results):

    print("\n===== BENCHMARK COMPARISON =====")

    print(

        f"{'Scenario':<24}"

        f"{'Strategy':<9}"

        f"{'Status':<17}"

        f"{'Done':>7}"

        f"{'Avg Wait':>12}"

        f"{'Max Wait':>12}"

        f"{'Busy Time':>12}"

        f"{'AI ms':>12}"
    )

    for result in results:

        metrics = result["metrics"]

        completion = (
            f"{metrics['completed_orders']}/"
            f"{metrics['total_orders']}"
        )

        print(

            f"{result['scenario']:<24}"

            f"{result['strategy']:<9}"

            f"{metrics['status']:<17}"

            f"{completion:>7}"

            f"{format_value(metrics['average_customer_wait_sec']):>12}"

            f"{format_value(metrics['max_customer_wait_sec']):>12}"

            f"{format_value(metrics['robot_busy_sec']):>12}"

            f"{format_value(metrics['total_ai_latency_ms']):>12}"
        )


def main():

    argument_parser = argparse.ArgumentParser()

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

    args = argument_parser.parse_args()

    if args.repeat < 1:

        raise ValueError(
            "Repeat must be at least one."
        )

    runner = BenchmarkRunner()

    results = []

    total_runs = (
        len(args.scenarios)

        * len(args.strategies)

        * args.repeat
    )

    current_run = 0

    print("\n===== PREBOT BENCHMARK =====")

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

                result["repeat"] = repeat

                results.append(result)

                metrics = result["metrics"]

                print(
                    "Status:",
                    metrics["status"]
                )

                print(
                    "Completed Orders:",
                    metrics["completed_orders"],
                    "/",
                    metrics["total_orders"]
                )

                print(
                    "Inventory Consistent:",
                    metrics["inventory_consistent"]
                )

                print(
                    "Duplicate Completions:",
                    metrics["duplicate_completions"]
                )

    print_comparison(results)

    # 결과 저장
    output_dir = (
        BASE_DIR
        / "data"
        / "benchmarks"
    )

    output_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    run_id = datetime.now().strftime(
        "%Y%m%d_%H%M%S_%f"
    )

    json_path = (
        output_dir
        / f"benchmark_{run_id}.json"
    )

    csv_path = (
        output_dir
        / f"benchmark_{run_id}.csv"
    )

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

    # CSV에는 요약 지표만 저장
    rows = []

    for result in results:

        rows.append({
            "scenario":
                result["scenario"],

            "strategy":
                result["strategy"],

            "repeat":
                result["repeat"],

            **result["metrics"]
        })

    with csv_path.open(
        "w",

        encoding="utf-8-sig",

        newline=""
    ) as file:

        writer = csv.DictWriter(
            file,

            fieldnames=list(
                rows[0].keys()
            )
        )

        writer.writeheader()

        writer.writerows(rows)

    print(
        "\nJSON Saved:",
        json_path
    )

    print(
        "CSV Saved:",
        csv_path
    )


if __name__ == "__main__":

    main()
