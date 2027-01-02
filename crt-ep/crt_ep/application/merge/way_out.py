"""What would have to go along so that nothing points upward: a closure of the plan and no advice. Whoever wants it writes the lines into the file of the map."""

from __future__ import annotations

from collections.abc import Mapping

from crt_ep.domain.package.regroup import goes_down
from crt_ep.domain.schema.identity import NodeId, path_of

from .plan import UPWARD, Plan


def way_out(plan: Plan, kinds: Mapping[NodeId, str]) -> tuple[dict[NodeId, str], dict[NodeId, str]]:
    """({process: the package of code it would have to go to}, the same of what has no business there). When all of them go, nothing points upward."""
    upward = {finding.about: finding.needs for finding in plan.findings if finding.what == UPWARD}
    found = sorted(goes_down(upward, plan.needs, plan.parts, plan.levels).items(), key=lambda one: path_of(one[0]))
    helps = {node: to for node, to in found if kinds.get(node) == "process" and plan.levels.number[to] == 3}
    return helps, {node: to for node, to in found if node not in helps}
