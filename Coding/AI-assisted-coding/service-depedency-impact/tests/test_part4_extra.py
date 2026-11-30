# NEW FILE: adversarial tests added for Part 4.
from __future__ import annotations

import random
import time
import unittest

from path_utils import is_same_or_ancestor, normalize_path
from service_dependency import build_impact_chains


def svc(reads: list[str], writes: list[str]) -> dict[str, list[str]]:
    return {"reads_from": reads, "writes_to": writes}


def reference_chain(spec: dict, deleted: str) -> list[str]:
    # Independent: hop distance from the initially affected set by repeated rounds, then sort by (hops, id).
    norm = {sid: ([normalize_path(p) for p in c.get("reads_from", [])],
                  [normalize_path(p) for p in c.get("writes_to", [])]) for sid, c in spec.items()}
    hops = {sid: 0 for sid, (r, w) in norm.items() if any(is_same_or_ancestor(deleted, p) for p in r + w)}
    changed = True
    while changed:
        changed = False
        for writer, (_, writes) in norm.items():
            for reader, (reads, _) in norm.items():
                if writer in hops and reader != writer and set(writes) & set(reads):
                    if hops[writer] + 1 < hops.get(reader, 10**9):
                        hops[reader] = hops[writer] + 1
                        changed = True
    return sorted(hops, key=lambda sid: (hops[sid], sid))


class TestPart4PropagationExtra(unittest.TestCase):
    def test_each_layer_is_sorted_as_a_whole_not_by_parent(self):
        spec = {"a": svc(["/del"], ["/pa"]), "b": svc(["/del"], ["/pb"]),
                "z": svc(["/pa"], []), "c": svc(["/pb"], [])}
        # A FIFO queue would give a, b, z, c (z found first, via a). Layer order sorts c before z.
        self.assertEqual({"/del": ["a", "b", "c", "z"]}, build_impact_chains(spec, ["/del"]))

    def test_cycle_terminates_and_lists_each_service_once(self):
        spec = {"a": svc(["/del", "/pb"], ["/pa"]), "b": svc(["/pa"], ["/pb"])}
        self.assertEqual({"/del": ["a", "b"]}, build_impact_chains(spec, ["/del"]))

    def test_diamond_reaches_the_join_once(self):
        spec = {"a": svc(["/del"], ["/x"]), "b": svc(["/x"], ["/y"]), "c": svc(["/x"], ["/z"]),
                "d": svc(["/y", "/z"], [])}
        self.assertEqual({"/del": ["a", "b", "c", "d"]}, build_impact_chains(spec, ["/del"]))

    def test_service_hit_directly_and_downstream_stays_in_the_first_layer(self):
        spec = {"a": svc(["/del"], ["/x"]), "b": svc(["/x", "/del/sub"], [])}
        self.assertEqual({"/del": ["a", "b"]}, build_impact_chains(spec, ["/del"]))

    def test_unused_path_and_empty_input(self):
        spec = {"a": svc(["/x"], [])}
        self.assertEqual({"/nothing": []}, build_impact_chains(spec, ["/nothing"]))
        self.assertEqual({}, build_impact_chains(spec, []))

    def test_keys_are_normalized_deduplicated_and_in_input_order(self):
        spec = {"a": svc(["/x"], []), "b": svc(["/y"], [])}
        report = build_impact_chains(spec, ["y/", "//x", "/y"])
        self.assertEqual(["/y", "/x"], list(report))
        self.assertEqual({"/y": ["b"], "/x": ["a"]}, report)

    def test_reports_are_independent_per_deleted_path(self):
        spec = {"a": svc(["/p"], ["/q"]), "b": svc(["/q"], [])}
        report = build_impact_chains(spec, ["/p", "/q"])
        self.assertEqual({"/p": ["a", "b"], "/q": ["a", "b"]}, report)   # /q: a writes it, b reads it

    def test_service_reading_its_own_output_is_not_its_own_dependent(self):
        spec = {"a": svc(["/del", "/x"], ["/x"])}
        self.assertEqual({"/del": ["a"]}, build_impact_chains(spec, ["/del"]))

    def test_dependencies_use_exact_paths(self):
        spec = {"a": svc(["/del"], ["/out"]), "b": svc(["/out/part1"], [])}
        self.assertEqual({"/del": ["a"]}, build_impact_chains(spec, ["/del"]))

    def test_matches_an_independent_hop_count_on_random_graphs(self):
        rng = random.Random(6)
        paths = ["/a", "/a/b", "/b", "/c", "/d", "/e"]
        for _ in range(300):
            spec = {f"s{i}": svc(rng.sample(paths, rng.randint(0, 2)), rng.sample(paths, rng.randint(0, 2)))
                    for i in range(rng.randint(1, 7))}
            deleted = rng.sample(paths + ["/"], rng.randint(1, 3))
            report = build_impact_chains(spec, deleted)
            for path in report:
                self.assertEqual(reference_chain(spec, path), report[path], (spec, path))

    def test_long_chain_and_many_deleted_paths(self):
        n = 3000
        spec = {f"s{i:05d}": svc([f"/p{i}"], [f"/p{i + 1}"]) for i in range(n)}
        started = time.perf_counter()
        report = build_impact_chains(spec, [f"/p{i}" for i in range(0, n, 300)])
        self.assertLess(time.perf_counter() - started, 3.0)
        self.assertEqual(n, len(report["/p0"]))
        self.assertEqual([f"s{i:05d}" for i in range(n)], report["/p0"])


if __name__ == "__main__":
    unittest.main()
