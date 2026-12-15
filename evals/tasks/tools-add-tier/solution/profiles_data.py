"""Profile data: profile name -> tier -> model chain."""

PROFILES = {
    "alpha": {
        "planner": ["kimi-pro", "glm"],
        "executor": ["step", "minimax"],
        "fast": ["deepseek-flash"],
        "trivial": ["hy-flash"],
    },
    "beta": {
        "planner": ["kimi-pro"],
        "executor": ["deepseek-flash"],
        "fast": ["hy-flash"],
        "trivial": ["tiny"],
    },
}

TIERS = ("planner", "executor", "fast", "trivial", "review")
