"""ONE-side adapter for a fixed TITAN remediation plan. No execute option."""
import json
import sys


def submit(data, enqueue):
    criteria = data["criteria"]
    if not isinstance(criteria, list) or not 1 <= len(criteria) <= 24:
        raise ValueError("Expected 1 to 24 review criteria")
    if not all(isinstance(v, str) and v.strip() for v in [data["profile"], data["source"], *criteria]):
        raise ValueError("Invalid plan input")
    task = (
        f"Floor 08 only. Plan remediation for {data['profile']} record {data['source']}. "
        f"Requested criteria: {', '.join(criteria)}. Preserve the creative brief. "
        "Separate missing evidence from missing implementation. Give an owner, code or asset change, "
        "and measurable acceptance check for each. Do not publish, spend or claim fixes."
    )
    return {"id": enqueue("titan", task, mode="plan")["id"]}


if __name__ == "__main__":
    from openjarvis.one_agents.runtime import enqueue_job

    print(json.dumps(submit(json.load(sys.stdin), enqueue_job)))
