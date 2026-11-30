# NEW FILE: adversarial tests added for Part 2.
from __future__ import annotations

import copy
import random
import time
import unittest

from path_utils import normalize_path
from service_dependency import find_directly_affected_services
from tests.test_part2_direct_impact import sample_spec


class TestPart2DirectImpactExtra(unittest.TestCase):
    def test_nothing_deleted_or_no_services(self):
        self.assertEqual([], find_directly_affected_services(sample_spec(), []))
        self.assertEqual([], find_directly_affected_services({}, ["/warehouse"]))

    def test_parent_of_a_declared_path_is_not_an_exact_match(self):
        self.assertEqual([], find_directly_affected_services(sample_spec(), ["/warehouse/raw"]))

    def test_differently_spelled_paths_on_both_sides(self):
        spec = {"svc": {"reads_from": ["//data///in/"], "writes_to": []}}
        self.assertEqual(["svc"], find_directly_affected_services(spec, ["data/in//"]))

    def test_shared_path_affects_reader_and_writer_once_each(self):
        affected = find_directly_affected_services(sample_spec(), ["/warehouse/stage/orders",
                                                                   "/warehouse/stage/orders/"])
        self.assertEqual(["extract", "features"], affected)

    def test_service_reading_and_writing_the_same_path_is_listed_once(self):
        spec = {"loop": {"reads_from": ["/x"], "writes_to": ["/x"]}}
        self.assertEqual(["loop"], find_directly_affected_services(spec, ["/x"]))

    def test_deleting_root_only_hits_services_that_declare_root(self):
        spec = {"a": {"reads_from": ["/"], "writes_to": []}, "b": {"reads_from": ["/x"], "writes_to": []}}
        self.assertEqual(["a"], find_directly_affected_services(spec, ["//"]))

    def test_missing_keys_and_sorted_output(self):
        spec = {"zeta": {"writes_to": ["/p"]}, "alpha": {"reads_from": ["/p"]}, "mid": {}}
        self.assertEqual(["alpha", "zeta"], find_directly_affected_services(spec, ["/p"]))

    def test_paths_are_case_sensitive(self):
        self.assertEqual([], find_directly_affected_services(sample_spec(), ["/Warehouse/raw/orders"]))

    def test_spec_is_not_changed(self):
        spec = sample_spec()
        before = copy.deepcopy(spec)
        find_directly_affected_services(spec, ["/warehouse/trash"])
        self.assertEqual(before, spec)

    def test_matches_pairwise_comparison_on_random_catalogs(self):
        rng = random.Random(3)
        names = ["/a", "/a/b", "//a/b/", "/b", "/a/c", "a/b"]
        for _ in range(500):
            spec = {f"s{i}": {"reads_from": rng.sample(names, rng.randint(0, 2)),
                              "writes_to": rng.sample(names, rng.randint(0, 2))} for i in range(rng.randint(0, 6))}
            deleted = rng.sample(names, rng.randint(0, 3))
            expected = sorted(sid for sid, cfg in spec.items()
                              if any(normalize_path(p) == normalize_path(d)
                                     for p in cfg["reads_from"] + cfg["writes_to"] for d in deleted))
            self.assertEqual(expected, find_directly_affected_services(spec, deleted))

    def test_large_catalog(self):
        spec = {f"svc{i:05d}": {"reads_from": [f"/data/{i}/in"], "writes_to": [f"/data/{i}/out"]}
                for i in range(20_000)}
        deleted = [f"/data/{i}/in" for i in range(0, 20_000, 2)]
        started = time.perf_counter()
        affected = find_directly_affected_services(spec, deleted)
        self.assertLess(time.perf_counter() - started, 2.0)
        self.assertEqual(10_000, len(affected))


if __name__ == "__main__":
    unittest.main()
