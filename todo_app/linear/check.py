"""`./todo linear-check` (D8): fetch Linear fresh, diff it against the mirror, print drift.

Exit codes: 0 no drift, 1 drift found, 2 Linear sync is off or Linear could not be read.
Read-only: it never writes the mirror, so it can run next to the live app.
"""

from __future__ import annotations

import sys
from typing import Any, Callable, Dict, List, Optional

from todo_app import settings
from todo_app.linear import runtime
from todo_app.linear.interface import LinearSource, LinearSourceError
from todo_app.linear.mirror import LinearMirror

COMPARED_FIELDS: Dict[str, Callable[[Dict[str, Any]], Any]] = {
    "title": lambda issue: issue.get("title"),
    "state": lambda issue: (issue.get("state") or {}).get("id"),
    "dueDate": lambda issue: issue.get("dueDate"),
    "priority": lambda issue: issue.get("priority"),
    "assignee": lambda issue: (issue.get("assignee") or {}).get("id"),
    "team": lambda issue: (issue.get("team") or {}).get("id"),
    "description": lambda issue: issue.get("description"),
}


def find_drift(fresh: List[Dict[str, Any]], mirrored: List[Dict[str, Any]]) -> List[str]:
    """Human-readable drift lines; empty means the mirror matches Linear."""
    live = {issue["id"]: issue for issue in fresh}
    local = {issue["id"]: issue for issue in mirrored}
    lines = []
    for issue_id in sorted(live.keys() - local.keys()):
        lines.append(f"missing from mirror: {live[issue_id].get('identifier')} {live[issue_id].get('title')!r}")
    for issue_id in sorted(local.keys() - live.keys()):
        lines.append(f"in mirror but not in Linear: {local[issue_id].get('identifier')}")
    for issue_id in sorted(live.keys() & local.keys()):
        for field, read in COMPARED_FIELDS.items():
            if read(live[issue_id]) != read(local[issue_id]):
                lines.append(
                    f"{live[issue_id].get('identifier')} {field}: mirror {read(local[issue_id])!r} != Linear {read(live[issue_id])!r}"
                )
    return lines


def run(source: Optional[LinearSource] = None, mirror: Optional[LinearMirror] = None, out=print) -> int:
    if source is None:
        if not runtime.is_enabled():
            out("Linear sync is off. Set LINEAR_SYNC_ENABLED=true and LINEAR_API_KEY in .env to use linear-check.")
            return 2
        source = runtime.build_source()
    mirror = mirror or LinearMirror(settings.LINEAR_MIRROR_PATH)
    try:
        fresh = source.fetch_changed_issues(None)
    except LinearSourceError as exc:
        out(f"Could not read Linear: {exc}")
        return 2
    drift = find_drift(fresh, mirror.issues())
    out(f"Linear: {len(fresh)} issues. Mirror: {len(mirror.issue_ids())} issues, last synced {mirror.last_synced_at or 'never'}.")
    if not drift:
        out("No drift: the mirror matches Linear.")
        return 0
    out(f"Drift ({len(drift)}):")
    for line in drift:
        out(f"  {line}")
    out("A change made in the last poll interval can show here; run again to confirm.")
    return 1


def main() -> None:
    sys.exit(run())


if __name__ == "__main__":
    main()
