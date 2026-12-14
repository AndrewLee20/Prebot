RECOVERY_QUESTIONS = {
    "recovery_action": {
        "type": "choice",
        "instructions": (
            "Select the most appropriate immediate next action "
            "based on the current robot state. "
            "Safety is mandatory and has the highest priority, "
            "followed by hygiene, inventory availability, "
            "retry limits, and task efficiency. "
            "Never select an action whose preconditions "
            "are not satisfied."
        ),
        "criteria": {
            "retry_pick": (
                "Retry picking only if workspace_safe is true, "
                "cup_reusable is true, and retry_count "
                "is less than max_retries."
            ),
            "replace_cup": (
                "Prepare a new cup only if workspace_safe is true, "
                "cup_reusable is false, remaining_cups is greater "
                "than zero, and retry_count is less than max_retries."
            ),
            "hold_order": (
                "Put the current order on hold if workspace_safe "
                "is true and the required replacement item "
                "is unavailable."
            ),
            "request_human": (
                "Maintain a stopped state and request human "
                "intervention immediately if workspace_safe "
                "is false, the retry limit has been reached, "
                "or safe autonomous recovery is not possible."
            )
        }
    }
}