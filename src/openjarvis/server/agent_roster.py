"""Read-only cockpit roster; registration is independent of job history."""

from openjarvis.one_agents import floors_bridge


def status_agents(runtime_agents, live_stages):
    agents = {key: dict(value) for key, value in runtime_agents.items()}
    registry = floors_bridge.registry()
    if registry is not None:
        try:
            registered = registry.agents()
            for key, value in registered.items():
                if key not in agents:
                    agents[key] = {
                        "name": value.get("display_name") or key.upper(),
                        "role": value.get("role") or "Registered floor agent",
                        "floor_id": value.get("floor_id"),
                        "seat": value.get("seat"),
                        "reports_to": value.get("reports_to"),
                    }
        except Exception:
            # A missing/unreadable registry must not blank existing agents.
            pass
    return [{**value, **(live_stages.get(key) or {}), "id": key}
            for key, value in agents.items()]
