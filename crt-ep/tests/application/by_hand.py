"""A look made by hand, for tests that need no disk. No other test knows what stands in its tree."""

from crt_ep.infrastructure.files.look import Look


def look_of(paths, closed=(), base="packages"):
    """`paths`: {path from the workspace folder: its stamp, or None for a folder}; the folders above a path are there. `closed`: folders that would not say what is in them."""
    tree = {base: {}}

    def put(path, stamp):
        folder, _, name = path.rpartition("/")
        if folder not in tree:
            tree[folder] = {}
            put(folder, None)
        tree[folder][name] = list(stamp) if stamp else None
        if not stamp:
            tree.setdefault(path, {})

    for path, stamp in {**paths, **dict.fromkeys(closed)}.items():
        put(path, stamp)
    return Look(base, tree, refused={path: PermissionError(f"{path} is closed to us") for path in closed})
