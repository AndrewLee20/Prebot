
import argparse
import io

from datetime import datetime
from contextlib import redirect_stdout

import mlflow

from evaluation.scenarios import SCENARIOS

from evaluation.latency_benchmark import (
    LatencyBenchmarkRunner
)

from evaluation.mlflow_tracker import (
    MLflowTracker
)

from run_mlflow_benchmark import (
    save_results,
    print_result
)


# ==============================================
# 1. Latency-aware MLflow Tracker
# ==============================================

class LatencyMLflowTracker(MLflowTracker):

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
                "latency_aware_planning_v1",

            "api_latency_in_simulated_time":
                "planning_only",

            "planning_latency_included":
                True,

            "recovery_latency_included":
                False,

            "planning_time_source":
                "wall_clock"
        })

        return parameters

    def build_tags(self, result):

        tags = super().build_tags(
            result
        )

        tags["time_model"] = result[
            "time_model"
        ]

        tags["latency_aware"] = "true"

        return tags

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

        # 시간 모델에 대한 상세 기록
        with mlflow.start_run(
            run_id=info["run_id"]
        ):

            mlflow.log_dict(

                {
                    "time_model":
                        result["time_model"],

                    "latency_history":
                        result["report"][
                            "latency_history"
                        ]
                },

                "timing/latency_history.json"
            )

        return info


# ==============================================
# 2. 시간 모델 결과 출력
# ==============================================

def print_latency_result(result):

    metrics = result["metrics"]

    print(
        "Time Model:",
        result["time_model"]
    )

    print(
        "Planning Time:",
        metrics["planning_time_sec"],
        "sec"
    )

    print(
        "Robot Idle Time:",
        metrics["robot_idle_sec"],
        "sec"
    )

    print(
        "Total Elapsed Time:",
        metrics["total_elapsed_sec"],
        "sec"
    )

    print(
        "Last Completion:",
        metrics["last_completion_sec"],
        "sec"
    )

    print(
        "Discarded Plans:",
        metrics["discarded_plans"]
    )

    print(
        "Planning Time Ratio:",
        metrics["planning_time_ratio"]
    )

    print(
        "Robot Utilization:",
        metrics["robot_utilization"]
    )

    print(
        "Time Accounting Error:",
        metrics["time_accounting_error_sec"]
    )

    print(
        "Time Accounting Consistent:",
        metrics["time_accounting_consistent"]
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

        default="Prebot-Latency-Aware-Benchmark"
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

    tracker = LatencyMLflowTracker(

        tracking_uri=args.tracking_uri,

        experiment_name=args.experiment
    )

    runner = LatencyBenchmarkRunner(

        optimized=not args.legacy
    )

    results = []

    total_runs = (
        len(args.scenarios)
        * len(args.strategies)
        * args.repeat
    )

    current_run = 0

    print("\n===== LATENCY-AWARE BENCHMARK =====")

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
        "Recovery Latency Included:",
        False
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

                print_latency_result(
                    result
                )

    save_results(

        results,

        f"latency_{batch_id}"
    )

    print("\n===== LATENCY BENCHMARK SUMMARY =====")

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
