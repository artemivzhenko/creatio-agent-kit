"""What became of an apply, for people: what speaks against it and what to do, or what is to be known when it is done."""

from __future__ import annotations

from collections.abc import Sequence

from crt_ep.application.merge.applying import Outcome
from crt_ep.application.merge.comparing import may_publish
from crt_ep.application.ports.changes import Objection, Why
from crt_ep.application.ports.files import BOX, MARK
from crt_ep.domain.schema.identity import NodeId, path_of

from .state import told as told_of_one

SHOWN = 10  # names of one reason
AGAIN = " Run it again"
TEXTS = {
    Why.SYSTEM: "An apply runs on Windows only: elsewhere a rename replaces what is there, without a word.",
    Why.RUNS: "Another apply runs on this workspace. Wait until it is done.",
    Why.CUT_OFF: "An apply was cut off here, and the packages are between two states. Nothing is lost. Take it back with `merge back`:",
    Why.OF_ANOTHER: f"A merge was cut off here that this platform cannot take back: it is one of the current tree, or somebody has deleted or changed what lay in {BOX}. Then git is the way back, whatever the lines below say: `git status` shows what is another one, `git restore` brings back what was committed, and what is new you delete. At the end delete {MARK}:",
    Why.ORPHANED: f"Files of an apply lie here, and the journal that says where they belong is gone or cannot be read. Nothing was deleted. `git status` names what is missing in the packages: put these files back there, or keep them elsewhere. Then delete {BOX}, and {MARK} if it is there:",
    Why.NOT_CUT_OFF: "No apply was cut off here, so there is nothing to take back. One that was carried out is taken back in git.",
    Why.OTHER_PLAN: "The plan is another one than the dry run showed. Make the dry run again, look at it, and name the plan of now:",
    Why.TWO_ROLES: "One place has two roles in this apply, or differs from another one by its case alone:",
    Why.THERE: "Something is there already, or a file lies where a folder is to be:",
    Why.NOT_THERE: "This is to be moved or taken away, and no file is there that is spelled so:",
    Why.NAME: "This is no name a file can have, or one the platform keeps for itself:",
    Why.TOO_LONG: "These paths are longer than Windows takes (259 letters, a folder 247). Move the workspace nearer to the root of the disk, or give a shorter name:",
    Why.OTHER_DISK: "These folders lie on another disk than the workspace, by a link, and a file is not renamed from one disk to another:",
    Why.NO_GIT: "Git is the way back from a merge that is not wanted, and it cannot answer. Make a repository of the workspace and commit it once, or do what it says:",
    Why.NOT_COMMITTED: "These are not as in the last commit, so git cannot bring them back as they are. Commit them, or say yes to it:",
    Why.HIDDEN: "Git was told not to look if these have changed (`git update-index`). Take that back, or say yes to it:",
    Why.NOT_KEPT: "These go or are written over, and git does not have them. Commit them (git add -f), or say yes to it:",
    Why.NOT_COMPARED: "The comparison did not read these, so nobody knows if they are equal:",
    Why.CHANGED: f"These are other ones than when they were compared.{AGAIN}:",
    Why.HELD: "These are open in another program. Close it, and run it again:",
    Why.ERROR: "An error ended it:",
    Why.IN_THE_WAY: "These are not what the apply left here, or are not there. Put a file that was written there since in another folder, and one that is missing back in this place; then take the apply back once more:",
}


def told(outcome: Outcome) -> list[str]:
    cut = [one for one in outcome.objections if one.why is Why.CUT_OFF]
    lines = [line for one in cut for line in told_of(one)]  # first, for it says what to do, and then nothing is run again
    lines += [line.replace(f"{AGAIN}:", ":") if cut else line for one in outcome.objections if one not in cut for line in told_of(one)]
    against = may_publish(outcome.answer) if outcome.answer else {}
    for what, verdict in against.items():
        lines += told_of_one(path_of(what) if isinstance(what, NodeId) else outcome.answer.names.get(what, what[1]), verdict)
    if outcome.lost:
        lines += _names("Output of a build is taken out of the packages, and git does not have it. A build makes it again:", outcome.lost)
    if outcome.left:
        lines += _names("Another program did not let these go. They are of no use any more and can be deleted:", outcome.left)
    if outcome.kept:
        lines += _names("Nothing was deleted. These lie where the arrow says until the next apply begins:", outcome.kept)
    first = ("saved. Look at it, and commit it" if outcome.is_saved else "taken back: every file is where and what it was" if outcome.is_back else "it is not done, and the packages are between two states" if any(one.why in (Why.IN_THE_WAY, Why.CUT_OFF) for one in outcome.objections)
             else "not saved" if outcome.objections or against else "nothing speaks against it, and nothing was saved")
    return [first, *lines]


def told_of(one: Objection) -> list[str]:
    return _names(TEXTS[one.why], one.about)


def _names(text: str, names: Sequence[str]) -> list[str]:
    more = len(names) - SHOWN
    return [f"{text}{f' ({len(names)})' if more > 0 else ''}", *(f"  {name}" for name in names[:SHOWN]), *([f"  and {more} more"] if more > 0 else [])]
