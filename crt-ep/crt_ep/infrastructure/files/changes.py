"""Many files of many packages saved as one: `application/ports/changes.py` made real.

**Every step is a rename that replaces nothing, and the list of them is the way back.** What is new lies ready in a folder of its own, the box; what goes or is written over is put there, and it stays there when all is done, until the next
apply is about to begin. So nothing is deleted or written over on the way, and at each moment every file is whole at exactly one place. The list is the journal: it is on the disk before the first step, and while it is there an apply is
under way or was cut off. Done is one more rename, `journal` to `done`.

| | |
|---|---|
| a new file | `box/new/n` -> its place |
| one that moves | its place -> the new one |
| one written over | its place -> `box/old/n`, then `box/new/n` -> its place |
| one that goes | its place -> `box/old/n` |

Going back is the list from its end, each step the other way round if it was done. It asks nobody, and it can be cut off as well. Only on Windows, where a rename onto a file that is there fails; elsewhere it replaces that.

**The limit:** while an apply runs nobody else should write into the workspace. If somebody does, nothing is lost, but what is there then can be another thing than what was compared.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import time
import uuid
from collections import Counter
from collections.abc import Callable, Collection, Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import NamedTuple

from crt_ep.application.ports.changes import Changes, Digests, Done, Objection, Refused, Why
from crt_ep.application.ports.contents import Place
from crt_ep.application.ports.files import BOX, MARK, OWN_FOLDER

from .contents import OnDisk
from .files import decode_text
from .scan import norm
from .workspace import Workspace, package_of

_FILE, _FOLDER = 259, 247  # as Windows counts: in units of UTF-16
_NAME = re.compile(r'(?!(?:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9\xb9\xb2\xb3]) *(?:\.|$))[^\\/:*?"<>|\0-\x1f]*[^\\/:*?"<>|\0-\x1f. ]', re.I)  # of a file or a folder: none that Windows makes another one of, and no device
_NEW, _OLD = "new", "old"  # in the box
_RESERVED = frozenset(map(norm, (OWN_FOLDER, BOX, MARK, "packages")))  # no package: in a workspace without a folder of packages they lie beside each other


class _Step(NamedTuple):
    source: str  # as the others: from the root of the workspace
    to: str
    digest: str  # of what comes there
    old: str = ""  # where what is there goes first

    @property
    def is_new(self) -> bool:
        return self.source.startswith(f"{BOX}/")

    @property
    def was(self) -> str:
        """The place of a file that was there before, and has to be there again when this is taken back; "": there was none."""
        return self.to if self.old else "" if self.is_new else self.source


def root_of(path: Path | str) -> Path:
    """Of the workspace a path means, also when no package is there any more."""
    path = Path(os.path.abspath(path))
    return path.parent if norm(path.name) == norm("packages") else path


def interrupted(root: Path) -> Objection | None:
    """What was cut off here: an apply of this tree, or something nobody here can take back."""
    journal, done, draft = (_said(root / BOX / name) for name in ("journal", "done", "draft"))
    if journal:
        return Objection(Why.CUT_OFF, (str(root), *_words(journal)))
    unread = [f"{BOX}/{name}" for name, said in (("journal", journal), ("done", done), ("draft", draft)) if said == {}]
    if (old := _files_in(root / BOX / _OLD)) and not done or journal is not None:
        return Objection(Why.ORPHANED, (*unread, *(f"{BOX}/{_OLD}/{name}" for name in old)))
    try:
        lines = (root / MARK).read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return None
    # It is ours when it is that of the apply that is done, or of one that had not begun
    return None if any(said and f"id: {said['id']}" in lines for said in (done, draft)) else Objection(Why.OF_ANOTHER, (*lines, *(f"{name} cannot be read" for name in unread)))


class Saving:
    def __init__(self, path: Path | str):
        self._root = root_of(path)
        if not (self._root / BOX).is_dir() and Workspace(path).is_one:  # where a box is, there is a workspace, if with no package left
            raise ValueError(f"{path} is one package, and an apply is for a whole workspace")

    @contextmanager
    def opened(self) -> Iterator[Opened]:
        with self._alone():
            if cut := interrupted(self._root):
                raise Refused(cut)
            yield Opened(OnDisk(self._root))

    def back(self) -> Done:
        with self._alone():
            cut = interrupted(self._root)
            if not cut or cut.why is not Why.CUT_OFF:
                raise Refused(cut or Objection(Why.NOT_CUT_OFF))
            root, journal = self._root, _said(self._root / BOX / "journal")
            steps = [_Step(*step) for step in journal["steps"]]
            try:
                for source, to in _to_undo(root, steps):
                    _rename(root / source, root / to)
                for number, step in enumerate(steps):  # what lies in `new` is ours, but when somebody has written into it just before it was taken back
                    if step.is_new and _is_there(root / step.source) and _digest_of(root / step.source) != step.digest:
                        _rename(root / step.source, root / _apart(number))
                if missing := [step.was for step in steps if step.was and not _is_there(root / step.was)]:
                    raise Refused(Objection(Why.IN_THE_WAY, tuple(sorted(missing))))
                left = _without(root, journal["folders"])
                kept = tuple(f"{step.was or step.to} -> {path}" for number, step in enumerate(steps) for path in (_apart(number), step.old or step.to) if path.startswith(f"{BOX}/") and _is_there(root / path))
                return Done(left + _end(root), kept)
            except OSError as error:
                raise Refused(Objection(Why.ERROR, (str(error),)), cut) from error

    @contextmanager
    def _alone(self) -> Iterator[None]:
        if os.name != "nt":
            raise Refused(Objection(Why.SYSTEM))
        import msvcrt
        (self._root / OWN_FOLDER).mkdir(exist_ok=True)
        with open(self._root / OWN_FOLDER / "apply.lock", "a+b") as lock:  # the system lets it go when the process ends, however that is
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                raise Refused(Objection(Why.RUNS)) from None
            _settle(self._root)
            try:
                yield
            finally:
                _settle(self._root)


class Opened:
    def __init__(self, before: OnDisk):
        self.before = before

    def wrong(self, changes: Changes) -> tuple[Objection, ...]:
        look = self.before.look
        targets, sources = [*changes.write, *changes.rename.values()], [*changes.rename, *changes.remove]
        roles = Counter(norm(look.path(*place)) for place in (*targets, *sources))
        above = {norm(look.path(*place)) for place in targets}

        def is_there(place: Place) -> bool:
            path = look.path(*place)
            return isinstance(look.stamp(path), list) and look.as_on_disk(path) == path

        def is_taken(place: Place) -> bool:
            path = look.path(*place)
            if look.stamp(path) is not None and not (place in changes.write and is_there(place)):
                return True
            folders = ["/".join(path.split("/")[:end]) for end in range(1, path.count("/") + 1)]
            return any(isinstance(look.stamp(folder), list) or norm(folder) in above for folder in folders)

        def is_long(place: Place) -> bool:
            path = self.before.files.folder / "/".join(place)
            return _length(path) > _FILE or _length(path.parent) > _FOLDER

        found = ((Why.NAME, [place for place in targets if not all(map(_NAME.fullmatch, "/".join(place).split("/"))) or "/" in place[0] or norm(place[0]) in _RESERVED]), (Why.TWO_ROLES, [place for place in {*targets, *sources} if roles[norm(look.path(*place))] > 1]),
                 (Why.NOT_THERE, [place for place in sources if not is_there(place)]), (Why.THERE, [place for place in targets if is_taken(place)]), (Why.TOO_LONG, [place for place in targets if is_long(place)]))
        return tuple(Objection(why, tuple(sorted(look.path(*place) for place in places))) for why, places in found if places)

    def lay(self, changes: Changes) -> Ready:
        return Ready(self.before, changes)


class Ready(OnDisk):
    def __init__(self, before: OnDisk, changes: Changes):
        self.files, self._before, self._changes = before.files, before, changes
        box = self.files.root / BOX
        self._box = {place: box / _NEW / str(number) for number, place in enumerate(changes.write)}
        try:
            (box / _NEW).mkdir(parents=True)
            (box / ".gitignore").write_text("*\n", encoding="utf-8")  # git neither shows it nor cleans it away
            for place, file in self._box.items():
                file.write_bytes(changes.write[place])
        except FileExistsError:  # of a call before this one: it could not be taken away
            raise Refused(Objection(Why.HELD, tuple(f"{BOX}/{_NEW}/{name}" for name in _files_in(box / _NEW)))) from None
        except OSError as error:
            raise Refused(Objection(Why.ERROR, (str(error),))) from error
        self._source = {to: source for source, to in changes.rename.items()}
        self._gone = {*changes.rename, *changes.remove}
        path = before.look.path
        self.look = before.look.changed([path(*place) for place in self._gone], {path(*to): before.look.stamp(path(*source)) for to, source in self._source.items()} | {path(*place): [len(raw), 0] for place, raw in changes.write.items()})
        self._packages = {}
        for name in self.look.folders:
            if isinstance(self.look.stamp(path(name, "descriptor.json")), list):
                is_new, file = (name, "descriptor.json") in self._box or (name, "descriptor.json") in self._source, path(name, "descriptor.json")
                self._packages[name] = package_of(name, lambda name=name, file=file: decode_text(self.read(name, "descriptor.json"), Path(file)).text, file) if is_new else before.packages()[name]

    def read(self, package: str, path: str) -> bytes:
        place = package, path
        if place in self._box:
            return self._box[place].read_bytes()
        if place in self._gone:
            raise FileNotFoundError(f"{package}/{path} is not there then")
        return self._before.read(*self._source.get(place, place))

    def publish(self, seen: tuple[Digests, Digests], plan: str) -> Done:
        if objections := [*self._other_ones(seen), *self._held()]:
            raise Refused(*objections)
        root, steps = self.files.root, self._steps(seen)
        journal = {"id": uuid.uuid4().hex, "plan": plan, "packages": sorted(self._changes.packages), "steps": steps, "folders": sorted(self.look.tree.keys() - self._before.look.tree.keys())}
        _begin(root, journal)
        try:
            for step in steps:
                if step.old:
                    _rename(root / step.to, root / step.old)
                _rename(root / step.source, root / step.to)
            left = _without(root, self._before.look.tree.keys() - self.look.tree.keys())
            if others := self._afterwards(steps, seen[0]):
                # What somebody wrote into a file that moved is at its new place now, and the journal says from now on that it belongs to that file
                _write(root / BOX / "draft", journal | {"steps": [step if step.is_new or step.to not in others else step._replace(digest=_digest_of(root / step.to)) for step in steps]})
                os.replace(root / BOX / "draft", root / BOX / "journal")
                raise Refused(Objection(Why.CHANGED, tuple(sorted(others))), interrupted(root))
            return Done(left + _end(root), tuple(f"{step.was} -> {step.old or step.to}" for step in steps if step.old or step.to.startswith(f"{BOX}/")))
        except OSError as error:
            raise Refused(Objection(Why.ERROR, (str(error),)), *([cut] if (cut := interrupted(root)) else [])) from error

    def _steps(self, seen: tuple[Digests, Digests]) -> list[_Step]:
        """In their order. No other one would be wrong: each place has one role."""
        then, path = seen[1], self._before.look.path
        new = [_Step(file.relative_to(self.files.root).as_posix(), path(*place), then[place], f"{BOX}/{_OLD}/{number}" if self._is_there(place) else "") for number, (place, file) in enumerate(self._box.items())]
        return [*(step for step in new if not step.old), *(_Step(path(*source), path(*to), then[to]) for source, to in self._changes.rename.items()), *(step for step in new if step.old),
                *(_Step(path(*place), f"{BOX}/{_OLD}/{number}", _digest_of(self._path(place))) for number, place in enumerate(sorted(self._changes.remove), len(new)))]

    def _afterwards(self, steps: list[_Step], was: Digests) -> set[str]:
        """Once more, for somebody can have written between the last look and the rename: what has to be there and is another one or is not, and what is there again. Somebody has done that, and it is where he knows it."""
        root, path = self.files.root, self._before.look.path
        before = {path(*place): digest for place, digest in was.items()}
        found = {step.to for step in steps if _digest_of(root / step.to) != step.digest} | {step.source for step in steps if _is_there(root / step.source)}
        return found | {step.old for step in steps if step.old and _digest_of(root / step.old) != before[step.to]}

    def _other_ones(self, seen: tuple[Digests, Digests]) -> Iterator[Objection]:
        """All is asked once more: the size and time of everything, for what was only read counts as well, and the content of what is touched. So one thing is not seen: a file that was only read, and that has other bytes by now,
        as many of them, and its old time. Nothing does that by itself."""
        was, then = seen
        known = [(self._box[place], then.get(place), place) for place in self._box]
        known += [(self._path(source), digest if (digest := was.get(source)) == then.get(to) else None, source) for source, to in self._changes.rename.items()]
        built = self._before.built()
        known += [(self._path(place), was.get(place), place) for place in (*self._changes.write, *self._changes.remove) if self._is_there(place) and not (place in built and place in self._changes.remove)]
        if unread := [place for _, digest, place in known if not isinstance(digest, str)]:
            yield Objection(Why.NOT_COMPARED, self._named(unread))
        others = {self.look.path(*place) for file, digest, place in known if isinstance(digest, str) and _digest_of(file) != digest}
        if others := others | self._before.look.other_than(self.files.look()):
            yield Objection(Why.CHANGED, tuple(sorted(others)))

    def _held(self) -> Iterator[Objection]:
        """A file that another program has open can often be written to and not renamed. Renaming it onto itself changes nothing, and fails just then."""
        touched = {place for place in (*self._changes.write, *self._gone) if self._is_there(place)}
        if held := [place for place in touched if not _is_free(self._path(place))]:
            time.sleep(0.5)  # a scanner that has just looked at it lets it go
            held = [place for place in held if not _is_free(self._path(place))]
        if held:
            yield Objection(Why.HELD, self._named(held))
        folders = {next(folder for folder in self._path(place).parents if folder.is_dir()) for place in (*self._gone, *self._source, *self._box)}
        if others := [folder for folder in folders if os.stat(folder).st_dev != os.stat(self.files.root / BOX).st_dev]:
            yield Objection(Why.OTHER_DISK, tuple(sorted(map(str, others))))

    def _path(self, place: Place) -> Path:
        return self.files.folder / "/".join(place)

    def _is_there(self, place: Place) -> bool:
        return self._before.look.stamp(self._before.look.path(*place)) is not None

    def _named(self, places: Collection[Place]) -> tuple[str, ...]:
        return tuple(sorted(self.look.path(*place) for place in places))


def _to_undo(root: Path, steps: list[_Step]) -> list[tuple[str, str]]:
    """The renames of going back, the last step first. `Refused` before anything is touched when a file is not what the apply left there, or one that was there is nowhere."""
    found, wrong = [], []
    for number, step in reversed([*enumerate(steps)]):
        renames, in_the_way = (_undo_over if step.old else _undo_new if step.is_new else _undo_away)(root, step, number)
        found += renames
        wrong += in_the_way
    if wrong:
        raise Refused(Objection(Why.IN_THE_WAY, tuple(sorted(wrong))))
    return found


type _Undone = tuple[list[tuple[str, str]], list[str]]  # the renames, and what is in the way


def _undo_new(root: Path, step: _Step, _: int) -> _Undone:
    """Nobody else writes in the box: what is in `new` has not been put in its place, and what is there is somebody's."""
    if _is_there(root / step.source) or not _is_there(root / step.to):
        return [], []
    return [(step.to, step.source)], [] if _digest_of(root / step.to) == step.digest else [step.to]


def _undo_over(root: Path, step: _Step, _: int) -> _Undone:
    """One step with three states. In each the file that was there is in its place or in the box, and nowhere else.

    | | its place | `old` | `new` |
    |---|---|---|---|
    | as it was | the one that was there | | ours |
    | taken away | | the one that was there | ours |
    | written over | ours | the one that was there | |
    """
    is_there, is_in_old, is_in_new = (_is_there(root / path) for path in (step.to, step.old, step.source))
    is_ours = is_there and _digest_of(root / step.to) == step.digest
    if not is_in_old:  # as it was; or all is back, and somebody took ours out of `new`
        return [], [] if is_there and (is_in_new or not is_ours) else [step.to]
    if not is_there:  # taken away
        return [(step.old, step.to)], []
    if _are_same(root / step.to, root / step.old):  # somebody has put it back
        return [], []
    if is_ours and not is_in_new:  # written over
        return [(step.to, step.source), (step.old, step.to)], []
    return [], [step.old, step.to] if is_in_new else [step.to]  # somebody's file is in its place


def _undo_away(root: Path, step: _Step, number: int) -> _Undone:
    """One that moved, to another place or into the box. At both ends: the two are compared with each other. The same, and somebody has put it back, and ours goes into the box; not the same, and nobody here can say which one counts."""
    is_kept = step.to.startswith(f"{BOX}/")
    if not _is_there(root / step.to):
        return [], [] if _is_there(root / step.source) else [step.source]
    if _is_there(root / step.source):
        return [] if is_kept else [(step.to, _apart(number))], [] if _are_same(root / step.source, root / step.to) else [step.source, step.to]
    return [(step.to, step.source)], [] if is_kept or _digest_of(root / step.to) == step.digest else [step.to]


def _words(journal: dict) -> list[str]:
    return ["command: merge apply", f"packages: {', '.join(journal['packages'])}", f"plan: {journal['plan']}"]


def _said(file: Path) -> dict | None:
    """Of a journal, under each of its names. None: it is not there. Empty: it is, and cannot be read."""
    try:
        said = json.loads(file.read_text(encoding="utf-8"))
        return said if isinstance(said, dict) and "id" in said else {}
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError):
        return {}


def _write(file: Path, journal: dict) -> None:
    with open(file, "w", encoding="utf-8") as writing:
        json.dump(journal, writing)
        writing.flush()
        os.fsync(writing.fileno())


def _begin(root: Path, journal: dict) -> None:
    """The last line is the beginning: up to there nothing has happened, and the next call takes away what is left of it. What the apply before this one kept goes here."""
    box = root / BOX
    _write(box / "draft", journal)
    try:
        with open(root / MARK, "x", encoding="utf-8") as mark:
            mark.write("\n".join([*_words(journal), "way back: not by git, but by merge back of crt-ep", f"id: {journal['id']}"]) + "\n")
    except FileExistsError:
        raise Refused(interrupted(root) or Objection(Why.HELD, (MARK,))) from None
    _delete(box / _OLD)
    if kept := _files_in(box / _OLD):
        raise Refused(Objection(Why.HELD, tuple(f"{BOX}/{_OLD}/{name}" for name in kept)))
    (box / "done").unlink(missing_ok=True)
    (box / _OLD).mkdir(exist_ok=True)
    os.replace(box / "draft", box / "journal")


def _end(root: Path) -> tuple[str, ...]:
    """With the first line it is done. The mark goes; when somebody holds it, the next call takes it away."""
    os.replace(root / BOX / "journal", root / BOX / "done")
    try:
        (root / MARK).unlink(missing_ok=True)
    except OSError:
        return (MARK,)
    return ()


def _settle(root: Path) -> None:
    """What is left of an apply that is done or had not begun, but for what it kept. What cannot be taken away now is taken away another time."""
    box = root / BOX
    if interrupted(root):
        return
    with suppress(OSError):  # as long as our mark is there, what says that it is ours stays
        (root / MARK).unlink(missing_ok=True)
        (box / "draft").unlink(missing_ok=True)
    _delete(box / _NEW if _files_in(box / _OLD) or (root / MARK).exists() else box)


def _delete(folder: Path) -> None:
    def writable(act: Callable[[str], None], path: str, _: BaseException) -> None:
        with suppress(OSError):
            os.chmod(path, stat.S_IWRITE)
            act(path)

    shutil.rmtree(folder, onexc=writable)


def _files_in(folder: Path) -> list[str]:
    return sorted(os.listdir(folder)) if folder.is_dir() else []


def _is_there(path: Path) -> bool:
    return os.path.lexists(path)


def _apart(number: int) -> str:
    """For what somebody wrote, or for one of two that are the same, while this step was taken back."""
    return f"{BOX}/{_OLD}/apart {number}"


def _are_same(one: Path, other: Path) -> bool:
    return _digest_of(one) == _digest_of(other) != ""


def _without(root: Path, folders: Collection[str]) -> tuple[str, ...]:
    """The deepest first. One with a file in it is somebody's; one that is empty and stays another program stands in, and it is named."""
    left = []
    for folder in sorted(folders, key=lambda folder: (-folder.count("/"), folder)):
        try:
            os.rmdir(root / folder)
        except OSError:
            if os.path.isdir(root / folder) and not os.listdir(root / folder):
                left.append(folder)
    return tuple(sorted(left))


def _rename(source: Path, to: Path) -> None:
    os.makedirs(to.parent, exist_ok=True)
    for wait in (0.05, 0.2, 0.5, 1.2):  # a scanner that has just looked at it lets it go
        try:
            return os.rename(source, to)
        except PermissionError:
            time.sleep(wait)
    return os.rename(source, to)


def _is_free(file: Path) -> bool:
    try:
        os.rename(file, file)
    except OSError:
        return False
    return True


def _digest_of(file: Path) -> str:
    """"": nobody can read it, or it is not there."""
    try:
        return hashlib.sha256(file.read_bytes()).hexdigest()
    except OSError:
        return ""


def _length(path: Path) -> int:
    return len(str(path).encode("utf-16-le", "surrogatepass")) // 2
