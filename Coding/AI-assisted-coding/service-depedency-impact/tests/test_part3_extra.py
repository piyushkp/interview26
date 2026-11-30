# NEW FILE: adversarial tests added for Part 3.
from __future__ import annotations

import random
import time
import unittest

from path_utils import is_same_or_ancestor
from service_dependency import find_directly_affected_services, find_tree_affected_services
from tests.test_part3_tree_impact import sample_spec


class TestPart3TreeImpactExtra(unittest.TestCase):
    def test_grandparent_deletion_reaches_deep_paths(self):
        self.assertEqual(["audit", "extract", "users"], find_tree_affected_services(sample_spec(), ["/warehouse"]))

    def test_deleting_root_affects_every_service_with_a_path(self):
        spec = {**sample_spec(), "idle": {}}
        self.assertEqual(["audit", "extract", "users"], find_tree_affected_services(spec, ["/"]))

    def test_shared_name_prefix_is_not_a_subtree(self):
        spec = {"backup": {"reads_from": ["/warehouse/raw_backup/orders"], "writes_to": []}}
        self.assertEqual([], find_tree_affected_services(spec, ["/warehouse/raw"]))

    def test_deleting_a_child_does_not_affect_the_parent(self):
        self.assertEqual([], find_tree_affected_services(sample_spec(), ["/warehouse/raw/orders/archive/2024"]))
        self.assertEqual(["audit"], find_tree_affected_services(sample_spec(), ["/warehouse/raw/orders/archive"]))

    def test_write_paths_count_too(self):
        self.assertEqual(["audit", "extract", "users"],
                         find_tree_affected_services(sample_spec(), ["/warehouse/stage", "/warehouse/reports"]))

    def test_overlapping_deleted_paths_list_each_service_once(self):
        affected = find_tree_affected_services(sample_spec(), ["/warehouse", "/warehouse/raw", "//warehouse/raw/"])
        self.assertEqual(["audit", "extract", "users"], affected)

    def test_tree_result_always_includes_the_direct_result(self):
        rng = random.Random(4)
        names = ["/a", "/a/b", "/a/b/c", "/b", "/ab", "/"]
        for _ in range(300):
            spec = {f"s{i}": {"reads_from": rng.sample(names, rng.randint(0, 2)),
                              "writes_to": rng.sample(names, rng.randint(0, 1))} for i in range(5)}
            deleted = rng.sample(names, rng.randint(0, 2))
            self.assertLessEqual(set(find_directly_affected_services(spec, deleted)),
                                 set(find_tree_affected_services(spec, deleted)))

    def test_matches_pairwise_ancestor_checks_on_random_catalogs(self):
        rng = random.Random(5)
        segments = ["a", "b", "ab"]
        def random_path():
            return "/" + "/".join(rng.choice(segments) for _ in range(rng.randint(0, 4)))
        for _ in range(500):
            spec = {f"s{i}": {"reads_from": [random_path() for _ in range(rng.randint(0, 2))],
                              "writes_to": [random_path() for _ in range(rng.randint(0, 2))]}
                    for i in range(rng.randint(0, 6))}
            deleted = [random_path() for _ in range(rng.randint(0, 3))]
            expected = sorted(sid for sid, cfg in spec.items()
                              if any(is_same_or_ancestor(d, p) for p in cfg["reads_from"] + cfg["writes_to"]
                                     for d in deleted))
            self.assertEqual(expected, find_tree_affected_services(spec, deleted))

    def test_large_catalog_with_deep_paths(self):
        spec = {f"svc{i:05d}": {"reads_from": [f"/data/{i % 100}/{i}/x/y/z"], "writes_to": [f"/out/{i}"]}
                for i in range(20_000)}
        deleted = [f"/data/{k}" for k in range(0, 100, 2)] + [f"/unrelated/{k}" for k in range(10_000)]
        started = time.perf_counter()
        affected = find_tree_affected_services(spec, deleted)
        self.assertLess(time.perf_counter() - started, 2.0)
        self.assertEqual(10_000, len(affected))


if __name__ == "__main__":
    unittest.main()
