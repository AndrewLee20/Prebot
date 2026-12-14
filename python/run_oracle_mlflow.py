
import argparse
import json

from pathlib import Path

import mlflow


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--input",
        required=True
    )

    parser.add_argument(
        "--tracking-uri",
        default="http://127.0.0.1:5000"
    )

    parser.add_argument(
        "--experiment",
        default="Prebot-Oracle-Benchmark"
    )

    args = parser.parse_args()

    path = Path(args.input)

    results = json.loads(
        path.read_text(encoding="utf-8")
    )

    mlflow.set_tracking_uri(
        args.tracking_uri
    )

    mlflow.set_experiment(
        args.experiment
    )

    logged_runs = 0

    for result in results:

        scenario = result["scenario"]

        oracle = result["oracle"]

        with mlflow.start_run(
            run_name=f"{scenario}_oracle"
        ):

            mlflow.log_params({

                "scenario": scenario,

                "strategy": "oracle",

                "evaluation_scope":
                    "initial_static_planning_snapshot",

                "order_count":
                    oracle["order_count"],

                "task_count":
                    oracle["task_count"],

                "planning_latency_in_cost": False,

                "execution_failures_in_cost": False,

                "physical_execution_authorized": False
            })

            for key in (
                "theoretical_candidate_count",
                "feasible_candidate_count",
                "rejected_candidate_count",
                "pareto_candidate_count",
                "search_latency_ms"
            ):

                mlflow.log_metric(
                    key,
                    oracle[key]
                )

            for key, value in (
                oracle["ideal_metrics"].items()
            ):

                mlflow.log_metric(
                    f"ideal_{key}",
                    value
                )

            mlflow.log_dict(
                oracle,
                "oracle/search_result.json"
            )

            mlflow.log_dict(
                oracle["pareto_frontier"],
                "oracle/pareto_frontier.json"
            )

            mlflow.set_tag(
                "source_file",
                path.name
            )

        logged_runs += 1

        for strategy, evaluation in (
            result["evaluations"].items()
        ):

            with mlflow.start_run(
                run_name=f"{scenario}_{strategy}"
            ):

                mlflow.log_params({

                    "scenario": scenario,

                    "strategy": strategy,

                    "evaluation_scope":
                        "initial_static_planning_snapshot",

                    "order_sequence": ",".join(
                        map(
                            str,
                            evaluation["order_sequence"]
                        )
                    ),

                    "planning_latency_in_cost": False,

                    "execution_failures_in_cost": False
                })

                for key, value in (
                    evaluation["metrics"].items()
                ):

                    if isinstance(
                        value,
                        (int, float)
                    ):

                        mlflow.log_metric(
                            key,
                            value
                        )

                mlflow.log_metric(
                    "is_pareto_optimal",
                    int(
                        evaluation["is_pareto_optimal"]
                    )
                )

                mlflow.log_metric(
                    "dominating_candidate_count",
                    evaluation[
                        "dominating_candidate_count"
                    ]
                )

                for key, gap in (
                    evaluation["optimality_gaps"].items()
                ):

                    mlflow.log_metric(
                        f"{key}_absolute_gap",
                        gap["absolute_gap"]
                    )

                    if (
                        gap["relative_gap_percent"]
                        is not None
                    ):

                        mlflow.log_metric(
                            f"{key}_gap_percent",
                            gap["relative_gap_percent"]
                        )

                if (
                    strategy == "ai"

                    and result[
                        "ai_prediction_consistent"
                    ] is not None
                ):

                    mlflow.log_metric(

                        "ai_prediction_consistent",

                        int(
                            result[
                                "ai_prediction_consistent"
                            ]
                        )
                    )

                mlflow.log_dict(
                    evaluation,
                    "evaluation/plan_quality.json"
                )

                mlflow.set_tag(
                    "source_file",
                    path.name
                )

            logged_runs += 1

    print("\n===== ORACLE MLFLOW SUMMARY =====")

    print("Experiment:", args.experiment)

    print("Logged Runs:", logged_runs)

    print("External AI API Calls: 0")

    print("Tracking UI:", args.tracking_uri)


if __name__ == "__main__":

    main()
