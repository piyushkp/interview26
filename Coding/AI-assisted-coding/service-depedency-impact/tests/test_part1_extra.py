# NEW FILE: adversarial tests added for Part 1.
from __future__ import annotations

import posixpath
import random
import unittest

from path_utils import is_same_or_ancestor, normalize_path


class TestPart1PathNormalizationExtra(unittest.TestCase):
    def test_every_spelling_of_root_is_root(self):
        for text in ["/", "//", "///", "", "   ", " / "]:
            self.assertEqual("/", normalize_path(text), repr(text))

    def test_relative_paths_become_absolute(self):
        self.assertEqual("/warehouse/trash", normalize_path("warehouse/trash/"))

    def test_normalizing_twice_changes_nothing(self):
        for text in ["//a///b/", "/", "a", "/a/b/c"]:
            once = normalize_path(text)
            self.assertEqual(once, normalize_path(once))

    def test_dots_and_inner_spaces_are_kept_as_names(self):
        self.assertEqual("/a/./b/..", normalize_path("/a/./b/.."))
        self.assertEqual("/my dir/file", normalize_path("/my dir/file/"))

    def test_root_is_ancestor_of_everything_including_itself(self):
        for path in ["/", "/a", "//a/b/", ""]:
            self.assertTrue(is_same_or_ancestor("/", path), path)
            self.assertTrue(is_same_or_ancestor("//", path), path)

    def test_nothing_but_root_is_an_ancestor_of_root(self):
        self.assertFalse(is_same_or_ancestor("/a", "/"))

    def test_shared_prefix_is_not_an_ancestor(self):
        self.assertFalse(is_same_or_ancestor("/warehouse/raw", "/warehouse/raw_backup"))
        self.assertFalse(is_same_or_ancestor("/a", "/ab/c"))

    def test_child_is_not_ancestor_of_parent(self):
        self.assertFalse(is_same_or_ancestor("/a/b", "/a"))

    def test_same_path_in_different_spellings(self):
        self.assertTrue(is_same_or_ancestor("a/b//", "//a/b"))

    def test_matches_posixpath_on_random_paths(self):
        rng = random.Random(1)
        for _ in range(3000):
            parts = [rng.choice(["a", "b", "ab", ""]) for _ in range(rng.randint(0, 6))]
            text = ("/" if rng.random() < 0.7 else "") + "/".join(parts) + ("/" * rng.randint(0, 2))
            # normpath keeps exactly two leading slashes ("//a", a POSIX quirk); we always want one.
            expected = "/" + posixpath.normpath("/" + text).lstrip("/")
            self.assertEqual(expected, normalize_path(text), repr(text))

    def test_ancestor_matches_segment_prefix_on_random_paths(self):
        rng = random.Random(2)
        for _ in range(3000):
            a = [rng.choice("ab") for _ in range(rng.randint(0, 3))]
            b = [rng.choice("ab") for _ in range(rng.randint(0, 3))]
            expected = b[:len(a)] == a
            self.assertEqual(expected, is_same_or_ancestor("/" + "/".join(a), "/" + "/".join(b)), (a, b))


if __name__ == "__main__":
    unittest.main()
