"""Branch-name validation and worktree folder naming."""
import re


def validate_branch_name(raw, existing=()):
    """Return (ok, reason_code, branch) for a candidate branch name."""
    branch = raw.strip() if isinstance(raw, str) else ""
    if not branch:
        return False, "empty", branch
    if re.search(r"[\s\x00-\x1f\x7f]", branch):
        return False, "space_or_control", branch
    if branch.startswith("-"):
        return False, "leading_dash", branch
    if branch.startswith("/") or branch.endswith("/"):
        return False, "slash_edge", branch
    if ".." in branch:
        return False, "double_dot", branch
    if "@{" in branch:
        return False, "at_brace", branch
    if branch.endswith("."):
        return False, "trailing_dot", branch
    if branch.endswith(".lock"):
        return False, "lock_suffix", branch
    if branch in existing:
        return False, "exists", branch
    return True, "", branch


def worktree_folder_name(branch):
    """Folder-safe name for a branch: slashes become dashes."""
    clean = branch.replace("/", "-").replace("\\", "-")
    return clean if clean else "worktree"
