
import json

from pathlib import Path

from schemas.robot_state import (
    EnvironmentState,
    RobotState
)


class RobotStateManager:

    def __init__(self, state: RobotState):

        self.state = state

    @staticmethod
    def load_environment(file_path):

        path = Path(file_path)

        with path.open(
            "r",
            encoding="utf-8"
        ) as file:

            data = json.load(file)

        return EnvironmentState.model_validate(
            data
        )

    def can_schedule(self):

        # 현재는 시뮬레이션 환경만 지원
        if not self.state.simulation_mode:

            return (
                False,
                "Live robot integration is not enabled."
            )

        # 비상 정지 상태 확인
        if self.state.emergency_stop:

            return (
                False,
                "Emergency stop is active."
            )

        # 작업 공간 안전 상태 확인
        if not self.state.workspace_safe:

            return (
                False,
                "Workspace is not safe."
            )

        # 로봇이 작업 대기 상태인지 확인
        if self.state.status != "idle":

            return (
                False,
                f"Robot status is {self.state.status}."
            )

        # 진행 중인 작업 확인
        if self.state.current_task_id is not None:

            return (
                False,
                "Another task is active."
            )

        if self.state.current_order_uid is not None:

            return (
                False,
                "Another order is active."
            )

        return (
            True,
            "Robot is ready for simulated scheduling."
        )

    def is_tray_available(self, tray_id):

        return (
            tray_id
            in self.state.available_trays
        )

    def get_snapshot(self):

        return self.state.model_dump(
            mode="json"
        )
