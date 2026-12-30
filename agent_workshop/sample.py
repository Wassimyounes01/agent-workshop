"""A small example in which two independent results must agree with a third."""

from .crew import run

GOAL = "Calculate the net number of tickets held after two sales and a partial refund."
REQUEST = {
    "goal": GOAL,
    "constraints": [
        "The sales are 18 and 27 tickets. Seven tickets were refunded.",
        "Use whole tickets. Do not include any buyer information.",
    ],
    "checks": [
        "Gross sales include both batches.",
        "The refund is counted once.",
        "The final answer is a single integer equal to gross sales minus refunds.",
    ],
}

SPEC = {
    **REQUEST,
    "tasks": [
        {
            "id": "sales",
            "goal": "Return only the gross ticket count.",
            "depends_on": [],
            "owns": [],
            "tokens": 500,
        },
        {
            "id": "refund",
            "goal": "Return the positive number of refunded tickets as digits only.",
            "depends_on": [],
            "owns": [],
            "tokens": 350,
        },
        {
            "id": "net",
            "goal": "Subtract refunds from sales. Return only the net count.",
            "depends_on": ["sales", "refund"],
            "owns": [],
            "tokens": 600,
        },
    ],
}


def demo(broken=False):
    def worker(task, inputs):
        if task["id"] == "sales":
            return str(18 + 27)
        if task["id"] == "refund":
            return "7"
        return str(int(inputs["sales"]) - int(inputs["refund"]) * (2 if broken else 1))

    def review(spec, outputs):
        expected = {"sales": "45", "refund": "7", "net": "38"}
        if outputs != expected:
            return {
                "passed": False,
                "evidence": "Counts differ from the three expected values.",
            }
        return {
            "passed": True,
            "evidence": "45 sales minus 7 refunds gives 38 tickets.",
        }

    return {"source": "offline arithmetic", **run(SPEC, worker, review)}
