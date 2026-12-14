
from schemas.execution import ExecutionResult
from planner.cost_calculator import CostCalculator


class SimulatedRobotExecutor:

    def __init__(
        self,
        calculator=None,
        failure_scenarios=None
    ):

        self.calculator = (
            calculator
            if calculator is not None
            else CostCalculator()
        )

        self.failure_scenarios = {
            task_id: list(scenarios)

            for task_id, scenarios
            in (failure_scenarios or {}).items()
        }

        self.execution_attempts = {}

    def execute(self, task):

        if task.status != "running":

            raise ValueError(
                "Only running tasks can be executed."
            )

        task_id = task.task_id

        attempt = (
            self.execution_attempts.get(
                task_id,
                0
            ) + 1
        )

        self.execution_attempts[
            task_id
        ] = attempt

        processing_time = (
            self.calculator.PROCESSING_TIMES[
                task.object_id
            ]
        )

        scenarios = self.failure_scenarios.get(
            task_id,
            []
        )

        # 지정된 실패 시나리오 실행
        if attempt <= len(scenarios):

            scenario = scenarios[attempt - 1]

            return ExecutionResult(
                task_id=task_id,

                status="failure",

                duration_sec=scenario.get(
                    "duration_sec",
                    processing_time
                ),

                failure_type=scenario[
                    "failure_type"
                ],

                object_consumed=scenario.get(
                    "object_consumed",
                    False
                ),

                object_reusable=scenario.get(
                    "object_reusable",
                    True
                ),

                message=scenario.get(
                    "message",
                    "Simulated task failure."
                )
            )

        # 정상 작업 실행
        return ExecutionResult(
            task_id=task_id,

            status="success",

            duration_sec=processing_time,

            failure_type=None,

            object_consumed=True,

            object_reusable=False,

            message=(
                f"Successfully placed "
                f"{task.object_id} "
                f"into {task.target}."
            )
        )
