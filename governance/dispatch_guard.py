"""Fail-closed migration guard. Standalone; integration into every writer required."""
import json

def permitted(raw: str, repo: str, issue: int) -> bool:
    try:
        q = json.loads(raw)
        if not isinstance(q, dict) or q.get("execution_enabled") is not True:
            return False
        items = q.get("items")
        if not isinstance(items, list):
            return False
        if type(issue) is not int or not isinstance(repo, str):
            return False
        matches = [x for x in items if isinstance(x, dict)
                   and x.get("repo") == repo and type(x.get("issue")) is int
                   and x["issue"] == issue]
        if len(matches) != 1:
            return False
        checks = matches[0].get("restart_checks")
        if not isinstance(checks, dict) or any(checks.get(k) is not True for k in (
                "production_verified", "requirements_verified", "authorization_verified")):
            return False
        if q.get("runtime_deployment_verified") is not True or q.get("owner_restart_approved") is not True:
            return False
        return (len(matches) == 1
                and matches[0].get("dispatch_enabled") is True
                and matches[0].get("status") == "ready")
    except (ValueError, TypeError, RecursionError):
        return False

def require_permission(raw: str, repo: str, issue: int) -> None:
    if not permitted(raw, repo, issue):
        raise PermissionError("Governance dispatch denied")
