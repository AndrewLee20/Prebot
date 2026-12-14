
from core.recovery_manager import RecoveryManager


class RuleBasedRecoveryManager(RecoveryManager):

    ACTION_PRIORITY = (
        "retry_pick",
        "replace_object",
        "hold_order",
        "request_human"
    )

    def decide(
        self,
        task,
        execution_result,
        robot_manager,
        inventory
    ):

        state = self.build_state(
            task,
            execution_result,
            robot_manager,
            inventory
        )

        allowed_actions = (
            self.get_allowed_actions(state)
        )

        action = next(
            (
                candidate

                for candidate
                in self.ACTION_PRIORITY

                if candidate in allowed_actions
            ),

            "request_human"
        )

        return {
            "state": state,

            "allowed_actions":
                allowed_actions,

            "action": action,

            "decision_method":
                "rule_based",

            "jev_called": False,

            "jev_result": None,

            "error_type": None
        }
