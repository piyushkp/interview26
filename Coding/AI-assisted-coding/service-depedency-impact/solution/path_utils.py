from __future__ import annotations

# AI prompt (Part 1):
#   In path_utils.py, fix `normalize_path(path: str) -> str` and check `is_same_or_ancestor(ancestor: str,
#   path: str) -> bool`. "/" becomes "" because the trailing-slash strip runs on the root. Strip whitespace,
#   split on "/", drop empty segments, return "/" + "/".join(segments) (so "", "/", "//" all give "/").
#   Keep relative input made absolute. Ancestor: equal, or ancestor is "/", or path starts with ancestor + "/"
#   (so "/a" is not an ancestor of "/ab"). Don't resolve "." or "..".


def normalize_path(path: str) -> str:
    # BUG FIX 1 (Part 1): stripping one trailing "/" after collapsing turned "/" (and "//") into "".
    # Splitting on "/" and dropping empty pieces collapses repeats, drops trailing slashes, and keeps root.
    segments = [segment for segment in path.strip().split("/") if segment]
    return "/" + "/".join(segments)


def is_same_or_ancestor(ancestor: str, path: str) -> bool:
    normalized_ancestor = normalize_path(ancestor)
    normalized_path = normalize_path(path)

    if normalized_ancestor == normalized_path:
        return True

    if normalized_ancestor == "/":
        return True   # CHANGED (Part 1): every normalized path is under root; no longer relies on "" + "/"

    return normalized_path.startswith(normalized_ancestor + "/")
