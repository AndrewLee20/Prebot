
import argparse
import io

from datetime import datetime
from contextlib import redirect_stdout

import mlflow

from evaluation.scenarios import SCENARIOS

from evaluation.full_latency_benchmark import (
    FullLatencyBenchmarkRunner
)

from run_latency_benchmark import (
    LatencyMLflowTracker,
    print_latency_result
)

from run_mlflow_benchmark import (
    print_result,
    save_results
)


# ==============================================
# 1. MLflow Tracker
# ==============================================

class FullLatencyMLflowTracker(
    LatencyMLflowTracker
):

    def build_parameters(
        self,
        scenario,
        strategy,
        repeat,
        batch_id
    ):

        parameters = super().build_parameters(
            scenario,
            strategy,
            repeat,
            batch_id
        )

        parameters.update({

            "time_model":
                "latency_aware_full_v2",

            "api_latency_in_simulated_time":
                "planning_and_recovery",

            "planning_latency_included":
                True,

            "recovery_latency_included":
                True,

            "recovery_time_source":
                "wall_clock"
        })

        return parameters

    def log_result(
        self,
        result,
        repeat,
        batch_id
    ):

        info = super().log_result(
            result=result,
            repeat=repeat,
            batch_id=batch_id
        )

        with mlflow.start_run(
            run_id=info["run_id"]
        ):

            mlflow.log_dict(
                {
                    "time_model":
                        result["time_model"],

                    "recovery_latency_history":
                        result["report"][
                            "recovery_latency_history"
                        ]
                },
                "timing/recovery_latency_history.json"
            )

        return info


# ==============================================
# 2. 복구 판단 시간 출력
# ==============================================

def print_full_latency_result(result):

    metrics = result["metrics"]

    print_latency_result(result)

    print(
        "Recovery Decision Time:",
        metrics["recovery_decision_time_sec"],
        "sec"
    )

    print(
        "Recovery Decision Count:",
        metrics["recovery_decision_count"]
    )

    print(
        "Total Decision Time:",
        metrics["total_decision_time_sec"],
        "sec"
    )

    print(
        "Total Decision Time Ratio:",
        metrics["total_decision_time_ratio"]
    )

    print(
        "Recovery Latency Included:",
        metrics["recovery_latency_included"]
    )


# ==============================================
# 3. 메인 실행
# ==============================================

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--tracking-uri",
        default="http://127.0.0.1:5000"
    )

    parser.add_argument(
        "--experiment",
        default="Prebot-Full-Latency-Benchmark"
    )

    parser.add_argument(
        "--scenarios",
        nargs="+",
        choices=SCENARIOS,
        default=["long_first"]
    )

    parser.add_argument(
        "--strategies",
        nargs="+",
        choices=["fifo", "sjf", "ai"],
        default=["fifo", "sjf"]
    )

    parser.add_argument(
        "--repeat",
        type=int,
        default=1
    )

    parser.add_argument(
        "--legacy",
        action="store_true",
        help="Use legacy AI planning"
    )

    parser.add_argument(
        "--verbose",
        action="store_true"
    )

    args = parser.parse_args()

    if args.repeat < 1:

        raise ValueError(
            "Repeat must be at least one."
        )

    batch_id = datetime.now().strftime(
        "%Y%m%d_%H%M%S_%f"
    )

    tracker = FullLatencyMLflowTracker(
        tracking_uri=args.tracking_uri,
        experiment_name=args.experiment
    )

    runner = FullLatencyBenchmarkRunner(
        optimized=not args.legacy
    )

    total_runs = (
        len(args.scenarios)
        * len(args.strategies)
        * args.repeat
    )

    results = []
    current_run = 0

    print("\n===== FULL LATENCY BENCHMARK =====")

    print("Experiment:", args.experiment)

    print("Time Model:", runner.time_model)

    print("Scenarios:", args.scenarios)

    print("Strategies:", args.strategies)

    print("Repeat:", args.repeat)

    print("Total Runs:", total_runs)

    print(
        "AI Optimization Enabled:",
        not args.legacy
    )

    print(
        "Planning Latency Included:",
        True
    )

    print(
        "Recovery Latency Included:",
        True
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

                mlflow_info = tracker.log_result(
                    result=result,
                    repeat=repeat,
                    batch_id=batch_id
                )

                result["mlflow"] = mlflow_info

                results.append(result)

                print_result(
                    result,
                    mlflow_info
                )

                print_full_latency_result(
                    result
                )

    save_results(
        results,
        f"full_latency_{batch_id}"
    )

    print("\n===== FULL LATENCY SUMMARY =====")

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
