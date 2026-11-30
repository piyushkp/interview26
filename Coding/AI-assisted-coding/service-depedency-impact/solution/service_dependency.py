from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from path_utils import is_same_or_ancestor, normalize_path


@dataclass(frozen=True)
class ServiceConfig:
    service_id: str
    reads_from: tuple[str, ...]
    writes_to: tuple[str, ...]


def load_services(spec: dict[str, dict[str, list[str]]]) -> list[ServiceConfig]:
    services: list[ServiceConfig] = []

    for service_id in sorted(spec.keys()):
        config = spec[service_id]
        reads = tuple(normalize_path(path)
                      for path in config.get("reads_from", []))
        writes = tuple(normalize_path(path)
                       for path in config.get("writes_to", []))
        services.append(ServiceConfig(service_id=service_id,
                        reads_from=reads, writes_to=writes))

    return services


# AI prompt (Part 2):
#   In service_dependency.py, implement `find_directly_affected_services(spec: dict[str, dict[str, list[str]]],
#   deleted_paths: list[str]) -> list[str]`. Normalize deleted paths into a set; use load_services (already
#   normalized, sorted by id). A service is affected if any reads_from or writes_to path is in the set (exact
#   match only, no descendants). Return sorted service ids, each once. Don't mutate spec.


def find_directly_affected_services(
    spec: dict[str, dict[str, list[str]]],
    deleted_paths: list[str],
) -> list[str]:
    # FILLED IN (Part 2): one set lookup per declared path; load_services already sorts by id.
    deleted = {normalize_path(path) for path in deleted_paths}
    return [
        service.service_id
        for service in load_services(spec)
        if any(path in deleted for path in (*service.reads_from, *service.writes_to))
    ]


# AI prompt (Part 3):
#   In service_dependency.py, implement `find_tree_affected_services(spec: dict[str, dict[str, list[str]]],
#   deleted_paths: list[str]) -> list[str]`. A service is affected if a path equals a deleted path or lies
#   under one. Normalize deleted paths into a set; for each declared path, walk its ancestors ("/", "/a",
#   "/a/b", ...) and check each against the set, so the cost is O(depth) per path, not O(deleted). Siblings
#   ("/a/b" vs "/a/c") and shared prefixes ("/a" vs "/ab") must not match. Return sorted ids, each once.


def _self_and_ancestors(path: str) -> list[str]:
    # NEW (Part 3): "/a/b/c" -> ["/", "/a", "/a/b", "/a/b/c"]; the path must already be normalized.
    if path == "/":
        return ["/"]
    segments = path[1:].split("/")
    return ["/"] + ["/" + "/".join(segments[:i]) for i in range(1, len(segments) + 1)]


def find_tree_affected_services(
    spec: dict[str, dict[str, list[str]]],
    deleted_paths: list[str],
) -> list[str]:
    # FILLED IN (Part 3): a path is hit if it or any ancestor was deleted. Ancestors are whole segments, so
    # "/a" never matches "/ab".
    deleted = {normalize_path(path) for path in deleted_paths}
    return _tree_affected(load_services(spec), deleted)


def _tree_affected(services: list[ServiceConfig], deleted: set[str]) -> list[str]:
    # CHANGED (Part 4): split out so build_impact_chains can reuse loaded services for every deleted path.
    return [
        service.service_id
        for service in services
        if any(ancestor in deleted
               for path in (*service.reads_from, *service.writes_to)
               for ancestor in _self_and_ancestors(path))
    ]


def build_dependency_graph(
    services: list[ServiceConfig],
) -> dict[str, list[str]]:
    writers_by_path: dict[str, list[str]] = {}
    service_by_id = {service.service_id: service for service in services}

    for service in services:
        for path in service.writes_to:
            writers_by_path.setdefault(path, []).append(service.service_id)

    adjacency: dict[str, set[str]] = {
        service.service_id: set() for service in services}

    for service in services:
        for path in service.reads_from:
            for writer_id in writers_by_path.get(path, []):
                if writer_id != service.service_id:
                    adjacency[writer_id].add(service.service_id)

    return {
        service_id: sorted(neighbors)
        for service_id, neighbors in adjacency.items()
        if service_id in service_by_id
    }


# AI prompt (Part 4):
#   In service_dependency.py, implement `build_impact_chains(spec: dict[str, dict[str, list[str]]],
#   deleted_paths: list[str]) -> dict[str, list[str]]`. Load services and build_dependency_graph once. For each
#   normalized deleted path (first-seen order, duplicates merged): start with the Part 3 affected services,
#   sorted; then BFS layer by layer, where the next layer is every unseen downstream service of the current
#   layer, sorted. Each service once per path; cycles must terminate. Return {path: [ids in that order]}.


def build_impact_chains(
    spec: dict[str, dict[str, list[str]]],
    deleted_paths: list[str],
) -> dict[str, list[str]]:
    # FILLED IN (Part 4): services and the graph are built once, then one layered BFS per deleted path.
    services = load_services(spec)
    downstream = build_dependency_graph(services)
    report: dict[str, list[str]] = {}
    for raw_path in deleted_paths:
        path = normalize_path(raw_path)
        if path in report:
            continue                                   # same path spelled twice: one report
        layer = _tree_affected(services, {path})       # already sorted
        seen = set(layer)
        order: list[str] = []
        while layer:
            order += layer
            # The whole next layer is sorted together; a plain FIFO queue would group it by parent instead.
            layer = sorted({reader for service_id in layer for reader in downstream[service_id]} - seen)
            seen.update(layer)
        report[path] = order
    return report
