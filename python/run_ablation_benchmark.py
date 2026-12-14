
import argparse
import csv
import json
import math

from pathlib import Path
from datetime import datetime

import mlflow

from evaluation.ablation_runner import AblationRunner


# ==============================================
# 1. MLflow 기록
# ==============================================

def log_result(
    trial,
    result,
    repeat,
    batch_id
):

    scenario = trial["scenario"]

    strategy = result["strategy"]

    run_name = (
        f"{scenario}_{strategy}_r{repeat:02d}"
    )

    with mlflow.start_run(
        run_name=run_name
    ) as run:

        mlflow.log_params({

            "scenario": scenario,

            "strategy": strategy,

            "repeat": repeat,

            "batch_id": batch_id,

            "order_count":
                trial["order_count"],

            "task_count":
                trial["task_count"],

            "evaluation_scope":
                trial["evaluation_scope"],

            "selection_method":
                result["selection_method"],

            "order_sequence":
                ",".join(
                    map(
                        str,
                        result["order_sequence"]
                    )
                ),

            "average_wait_weight":
                trial["weights"][
                    "average_customer_wait_sec"
                ],

            "maximum_wait_weight":
                trial["weights"][
                    "max_customer_wait_sec"
                ],

            "completion_time_weight":
                trial["weights"][
                    "total_completion_sec"
                ],

            "normalization_reference":
                "oracle_ideal_metrics",

            "shared_llm_candidate_pool": True,

            "shared_exact_candidate_pool": True,

            "simulation_mode": True,

            "physical_execution_authorized": False
        })

        for key, value in (
            result["metrics"].items()
        ):

            if (

                isinstance(value, (int, float))

                and math.isfinite(value)
            ):

                mlflow.log_metric(
                    key,
                    value
                )

        mlflow.log_metric(
            "oracle_reference_time_ms",
            trial["oracle_reference_time_ms"]
        )

        mlflow.log_dict(
            result,
            "ablation/strategy_result.json"
        )

        mlflow.log_dict(
            trial["ideal_metrics"],
            "oracle/ideal_metrics.json"
        )

        mlflow.log_dict(
            trial["oracle_pareto_frontier"],
            "oracle/pareto_frontier.json"
        )

        mlflow.set_tags({

            "evaluation_type":
                "scheduling_ablation",

            "time_model":
                "initial_planning_latency",

            "selection_error_type":
                result["selection_error_type"]
                or "none"
        })

        return run.info.run_id


# ==============================================
# 2. 전략별 결과 출력
# ==============================================

def print_result(result):

    metrics = result["metrics"]

    print(
        f"\n--- {result['strategy'].upper()} ---"
    )

    print(
        "Sequence:",
        " -> ".join(
            map(
                str,
                result["order_sequence"]
            )
        )
    )

    print(
        "Selection:",
        result["selection_method"]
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
        "Total Completion:",
        metrics["total_completion_sec"]
    )

    print(
        "Pareto Optimal:",
        bool(metrics["is_pareto_optimal"])
    )

    print(
        "Dominating Candidates:",
        metrics["dominating_candidate_count"]
    )

    print(
        "Unique Candidates:",
        metrics["unique_candidate_count"]
    )

    print(
        "Pareto Candidates:",
        metrics["pareto_candidate_count"]
    )

    print(
        "Objective Score:",
        round(
            metrics["objective_score"], 6
        )
    )

    print(
        "Latency-adjusted Score:",
        round(
            metrics["latency_adjusted_score"], 6
        )
    )

    print(
        "Latency-adjusted Average Wait:",
        round(
            metrics[
                "latency_adjusted_average_wait_sec"
            ],
            4
        )
    )

    print(
        "Latency-adjusted Maximum Wait:",
        round(
            metrics[
                "latency_adjusted_max_wait_sec"
            ],
            4
        )
    )

    print(
        "Generation Time:",
        round(
            metrics["generation_time_ms"], 3
        ),
        "ms"
    )

    print(
        "Selection Time:",
        round(
            metrics["selection_time_ms"], 3
        ),
        "ms"
    )

    print(
        "Decision Time:",
        round(
            metrics["decision_time_ms"], 3
        ),
        "ms"
    )

    print(
        "LLM Calls:",
        metrics["llm_calls"]
    )

    print(
        "JEV Calls:",
        metrics["jev_calls"]
    )

    print(
        "Total Tokens:",
        metrics["total_tokens"]
    )

    print(
        "Selection Error:",
        result["selection_error_type"]
    )

    print(
        "MLflow Run ID:",
        result.get("mlflow_run_id")
    )


# ==============================================
# 3. JSON / CSV 저장
# ==============================================

def save_results(trials, batch_id):

    output_dir = Path(
        "data/benchmarks"
    )

    output_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    json_path = output_dir / (
        f"ablation_benchmark_{batch_id}.json"
    )

    csv_path = output_dir / (
        f"ablation_benchmark_{batch_id}.csv"
    )

    json_path.write_text(

        json.dumps(
            trials,
            ensure_ascii=False,
            indent=2
        ),

        encoding="utf-8"
    )

    rows = []

    for trial in trials:

        for result in trial["results"]:

            scalar_metrics = {

                key: value

                for key, value
                in result["metrics"].items()

                if isinstance(
                    value,
                    (int, float, str, bool)
                )
                or value is None
            }

            rows.append({

                "scenario": trial["scenario"],

                "repeat": trial["repeat"],

                "strategy": result["strategy"],

                "order_sequence":
                    " -> ".join(
                        map(
                            str,
                            result["order_sequence"]
                        )
                    ),

                "selection_method":
                    result["selection_method"],

                "mlflow_run_id":
                    result.get("mlflow_run_id"),

                **scalar_metrics
            })

    fieldnames = list(

        dict.fromkeys(

            key

            for row in rows

            for key in row
        )
    )

    with csv_path.open(

        "w",

        encoding="utf-8",

        newline=""

    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=fieldnames
        )

        writer.writeheader()

        writer.writerows(rows)

    print("\nJSON Saved:", json_path.resolve())

    print("CSV Saved:", csv_path.resolve())


# ==============================================
# 4. 메인 실행
# ==============================================

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--tracking-uri",
        default="http://127.0.0.1:5000"
    )

    parser.add_argument(
        "--experiment",
        default="Prebot-Ablation-Benchmark"
    )

    parser.add_argument(
        "--scenarios",
        nargs="+",
        choices=["normal", "long_first"],
        default=["normal", "long_first"]
    )

    parser.add_argument(
        "--repeat",
        type=int,
        default=1
    )

    parser.add_argument(
        "--no-mlflow",
        action="store_true"
    )

    args = parser.parse_args()

    if args.repeat < 1:

        raise ValueError(
            "Repeat must be at least one."
        )

    if not args.no_mlflow:

        mlflow.set_tracking_uri(
            args.tracking_uri
        )

        mlflow.set_experiment(
            args.experiment
        )

    batch_id = datetime.now().strftime(
        "%Y%m%d_%H%M%S_%f"
    )

    trials = []

    total_trials = (

        len(args.scenarios)

        * args.repeat
    )

    print("\n===== ABLATION BENCHMARK =====")

    print("Experiment:", args.experiment)

    print("Scenarios:", args.scenarios)

    print("Repeat:", args.repeat)

    print("Paired Trials:", total_trials)

    print(
        "Strategy Evaluations:",
        total_trials * 6
    )

    print(
        "Expected LLM Logical Calls:",
        total_trials
    )

    print(
        "Maximum JEV Logical Calls:",
        total_trials * 2
    )

    print(
        "Weights:",
        AblationRunner.WEIGHTS
    )

    for scenario in args.scenarios:

        for repeat in range(
            1,
            args.repeat + 1
        ):

            print("\n" + "=" * 60)

            print(
                f"SCENARIO: {scenario} | "
                f"repeat={repeat}"
            )

            runner = AblationRunner()

            trial = runner.run_one(
                scenario
            )

            trial["repeat"] = repeat

            for result in trial["results"]:

                if not args.no_mlflow:

                    run_id = log_result(

                        trial,

                        result,

                        repeat,

                        batch_id
                    )

                    result["mlflow_run_id"] = (
                        run_id
                    )

                print_result(result)

            trials.append(trial)

            # 완료된 실험까지 저장하여
            # 이후 오류 발생 시 결과 보존
            save_results(
                trials,
                batch_id
            )

    print("\n===== ABLATION SUMMARY =====")

    print(
        "Completed Trials:",
        len(trials)
    )

    print(
        "Strategy Evaluations:",
        sum(
            len(trial["results"])
            for trial in trials
        )
    )

    print(
        "LLM Logical Calls:",
        sum(
            trial["physical_llm_calls"]
            for trial in trials
        )
    )

    print(
        "Reported JEV Logical Calls:",
        sum(
            trial["reported_jev_calls"]
            for trial in trials
        )
    )

    print(
        "Physical Execution Authorized:",
        False
    )


if __name__ == "__main__":

    main()
