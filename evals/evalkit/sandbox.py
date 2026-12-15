"""Sandboxed grading of model-written code.

Honest scope: this is isolation against accidents, NOT a security
boundary. The child runs as the same user, with the same filesystem
access and unrestricted network. It exists so that model code cannot
accidentally (or via a stray ``sys.exit``) fake a passing grade, leak
the parent's environment into a report, or hang the harness forever.
It does not defend against a determined adversary.

Design (per spec):
- A fresh temporary workspace per grading. Files are written in the
  order start -> model -> hidden (last, so the model cannot replace a
  test). The whole temp dir is deleted afterwards (with retries on
  Windows file locks).
- The child is a small bootstrap script in a separate ``_bootstrap``
  folder. It reads a random nonce from stdin BEFORE importing anything
  model-related, loads ONLY the hidden test modules by name (never
  discovery over the workspace, so tests the model edited or added
  cannot decide the grade), and only at the end writes a result JSON
  (nonce + counts) to a path given on the command line. Exit code 0
  proves nothing: model code calling ``sys.exit(0)`` or ``os._exit(0)``
  at import simply never writes the result file, so the parent grades
  it wrong.
- Environment is built from scratch (never a copy of ``os.environ``):
  only SYSTEMROOT/WINDIR/COMSPEC/PATHEXT, a minimal PATH
  (``%SYSTEMROOT%\\System32`` and ``%SYSTEMROOT%`` on Windows,
  ``/usr/bin:/bin`` on posix), TEMP/TMP/HOME/USERPROFILE pointing at
  the temp workspace, and the PYTHON* flags below.
- stdout/stderr go to FILES in a temp folder outside the workspace
  (not pipes), so a grandchild keeping the output open cannot hang the
  parent. On timeout the whole process tree is killed (Windows:
  ``taskkill /pid N /T /F``; posix: ``start_new_session`` + ``killpg``).
- Pass = result file exists AND nonce matches AND tests_run == expected
  AND failures == errors == skipped == 0. Output capped at 4000 chars.
"""
from __future__ import annotations

import ast
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

__all__ = ["GradeResult", "count_expected_tests", "run_hidden_tests"]

_OUTPUT_CAP = 4000


@dataclass
class GradeResult:
    passed: bool
    reason: str  # "pass" | "test_failures" | "no_result" | "timeout" | ...
    output: str  # child stdout+stderr, capped at 4000 chars
    tests_run: int = 0
    failures: int = 0
    errors: int = 0
    skipped: int = 0
    expected: int = 0


def _dotted_name(expr) -> str | None:
    """Dotted name of a Name/Attribute chain (``a.b.C``), unwrapping
    Subscript (``Generic[T]`` -> ``Generic``). None for anything else."""
    if isinstance(expr, ast.Subscript):
        expr = expr.value
    parts = []
    while isinstance(expr, ast.Attribute):
        parts.append(expr.attr)
        expr = expr.value
        if isinstance(expr, ast.Subscript):
            expr = expr.value  # defensive; Subscript wraps the whole chain
    if not isinstance(expr, ast.Name):
        return None
    parts.append(expr.id)
    parts.reverse()
    return ".".join(parts)


def _class_test_names(node: ast.ClassDef) -> set[str]:
    """test* names defined directly in a class body: FunctionDef /
    AsyncFunctionDef, plus simple ``test_x = lambda ...`` assignments
    (the loader counts callable attributes; a non-callable assignment
    such as ``test_x = 5`` is not counted by it)."""
    names: set[str] = set()
    for item in node.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if item.name.startswith("test"):
                names.add(item.name)
        elif isinstance(item, ast.Assign) and isinstance(item.value, ast.Lambda):
            for target in item.targets:
                if isinstance(target, ast.Name) and target.id.startswith("test"):
                    names.add(target.id)
        elif isinstance(item, ast.AnnAssign) and isinstance(item.value, ast.Lambda):
            if isinstance(item.target, ast.Name) and item.target.id.startswith("test"):
                names.add(item.target.id)
    return names


class _ClassInfo:
    """One top-level class definition in one hidden file."""

    __slots__ = ("key", "module", "name", "bases", "test_names", "imports")

    def __init__(self, key, module, node, imports):
        self.key = key            # (module dotted name, class name)
        self.module = module      # dotted module name of the file
        self.name = node.name
        # Raw base expressions (Name/Attribute/Subscript), for _resolve_base.
        self.bases = list(node.bases)
        self.test_names = _class_test_names(node)
        # Per-file import maps: bound name -> fully qualified dotted path.
        self.imports = imports    # {"unittest": "unittest", "TC": "unittest.TestCase", ...}


def _file_imports(tree: ast.Module) -> dict[str, str]:
    """Bound-name -> qualified dotted path for top-level imports.

    ``import unittest`` binds unittest -> unittest; ``import a.b as c``
    binds c -> a.b; ``from a import b as c`` binds c -> a.b. Relative
    imports (leading dots) are left unqualified-aliases only when the
    module part is known; they resolve against the registry by class
    name fallback in _resolve_base.
    """
    bound: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                bound[alias.asname or alias.name.split(".")[0]] = (
                    alias.name if alias.asname else alias.name.split(".")[0]
                )
                if alias.asname is None and "." in alias.name:
                    # ``import a.b`` binds a -> a (a.b reachable via attr).
                    bound[alias.name.split(".")[0]] = alias.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            for alias in node.names:
                qname = f"{mod}.{alias.name}" if mod else alias.name
                bound[alias.asname or alias.name] = qname
    return bound


_TESTCASE_ROOTS = frozenset({"unittest.TestCase", "unittest.case.TestCase"})


def count_expected_tests(hidden_files: dict[str, str]) -> int:
    """Count the tests the unittest loader will run from the hidden
    sources, mirroring ``loadTestsFromModule`` semantics by AST only.

    Pure AST: nothing in the hidden/model code is imported here.

    Loader behaviour approximated (verified by a throwaway probe of
    ``TestLoader.loadTestsFromModule``):

    - Only top-level classes of each module are considered (the loader
      scans the module dict; nested classes are invisible to it).
    - A class runs iff it derives from ``unittest.TestCase``. For each
      such runnable class the loader runs the union of the ``test*``
      callables defined on it and on ALL its ancestors (runnable or
      not -- a plain mixin combined with ``unittest.TestCase`` still
      contributes its ``test*`` methods; overriding a name counts it
      once per class). Total = sum over runnable classes of
      len(test set). This makes ``Base(TestCase)`` with ``test_a`` plus
      ``Sub(Base)`` with ``test_b`` count 3, matching the loader.
    - Module-level ``test*`` functions count 0 (the loader never runs
      them from a module).
    - ``test_x = lambda ...`` assignments count; non-callable
      assignments do not.

    Cross-file bases (``from helpers import Base``) resolve through a
    registry keyed by (module dotted name, class name) built from ALL
    hidden files, when the target module is among them.

    Approximation: a base that is neither the TestCase root nor
    resolvable in the registry (e.g. imported from model code) makes
    the class runnable -- this preserves the old behaviour for
    ``class T(SomeImportedBase)``. A class whose resolved bases are all
    known non-TestCase (no bases, ``object``, or a known local
    non-runnable class) contributes 0. Imported TestCase classes bound
    into a test module's namespace and module-level aliases
    (``Alias = Base``) also run under the real loader and are NOT
    counted here. Sources that fail to parse contribute 0.
    """
    # --- Build the class registry -------------------------------------
    # registry[(module, name)] -> _ClassInfo; also name -> [keys] for
    # fallback resolution when a plain class name matches exactly one
    # registered class across files.
    registry: dict[tuple[str, str], _ClassInfo] = {}
    by_name: dict[str, list[tuple[str, str]]] = {}
    for relpath, source in hidden_files.items():
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue
        module = _module_name(relpath)
        imports = _file_imports(tree)
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                info = _ClassInfo((module, node.name), module, node, imports)
                registry.setdefault(info.key, info)
                by_name.setdefault(node.name, []).append(info.key)

    def resolve_base(info: _ClassInfo, expr) -> tuple[str, str | None]:
        """Classify one base expression of ``info``.

        Returns ("root", None) for unittest.TestCase, ("local", key)
        for a registry class, ("object", None) for the builtin object,
        ("unknown", None) otherwise.
        """
        dotted = _dotted_name(expr)
        if dotted is None:
            return ("unknown", None)
        first, _, rest = dotted.partition(".")
        # Resolve the first component through the file's import aliases.
        if first in info.imports:
            qname = info.imports[first]
            full = qname + ("." + rest if rest else "")
            if full in _TESTCASE_ROOTS:
                return ("root", None)
            if full == "builtins.object":
                return ("object", None)
            # a.b.C form: check the registry by (module, classname).
            parts = full.rsplit(".", 1)
            if len(parts) == 2 and (parts[0], parts[1]) in registry:
                return ("local", (parts[0], parts[1]))
            return ("unknown", None)
        # No import binding for the head name.
        if dotted == "object":
            return ("object", None)
        if dotted in _TESTCASE_ROOTS:
            return ("root", None)
        # Plain name: same-module class first, then unique registry hit.
        if not rest:
            same = (info.module, dotted)
            if same in registry:
                return ("local", same)
            hits = by_name.get(dotted, [])
            if len(hits) == 1:
                return ("local", hits[0])
            if hits:
                # Ambiguous name but at least one candidate exists and
                # none is same-module; fall through to unknown (treated
                # runnable) rather than guessing a wrong lineage.
                return ("unknown", None)
            return ("unknown", None)
        # Dotted head not import-bound (e.g. ``helpers.Base`` without an
        # import statement): try registry by (prefix module, class name).
        mod_part, _, cls_part = dotted.rpartition(".")
        if (mod_part, cls_part) in registry:
            return ("local", (mod_part, cls_part))
        return ("unknown", None)

    # --- Resolved base edges per class --------------------------------
    edges: dict[tuple[str, str], list[tuple[str, str | None]]] = {
        info.key: [resolve_base(info, b) for b in info.bases]
        for info in registry.values()
    }

    # --- Runnable := transitively derives from the TestCase root, or --
    # transitively reaches an unknown external base. Memoised DFS with
    # cycle guard (in-progress nodes contribute nothing further).
    runnable_cache: dict[tuple[str, str], bool] = {}

    def is_runnable(key, stack) -> bool:
        if key in runnable_cache:
            return runnable_cache[key]
        if key in stack:  # cycle: no contribution from this path
            return False
        stack.add(key)
        result = False
        for kind, target in edges.get(key, []):
            if kind == "root" or kind == "unknown":
                result = True
                break
            if kind == "local" and target is not None and is_runnable(target, stack):
                result = True
                break
        stack.discard(key)
        runnable_cache[key] = result
        return result

    # --- Test set per class: own names + all resolved ancestors' -----
    def collect_test_names(key, stack, acc: set[str]) -> None:
        if key in stack:  # cycle guard
            return
        stack.add(key)
        acc |= registry[key].test_names
        for kind, target in edges.get(key, []):
            if kind == "local" and target is not None and target in registry:
                collect_test_names(target, stack, acc)
        stack.discard(key)

    total = 0
    for info in registry.values():
        if is_runnable(info.key, set()):
            names: set[str] = set()
            collect_test_names(info.key, set(), names)
            total += len(names)
    return total


def _module_name(relpath: str) -> str:
    """Module name for a hidden test file: directory parts + stem."""
    parts = [p for p in relpath.replace("\\", "/").split("/") if p not in ("", ".")]
    if not parts:
        return ""
    stem = parts[-1]
    if stem.endswith(".py"):
        stem = stem[:-3]
    parts[-1] = stem
    return ".".join(parts)


# --- Anti-monkeypatch bootstrap -----------------------------------------
# The child imports model code in-process. A persistent patch applied
# during that import (e.g. replacing TestCase.assertEqual with a no-op)
# must not be able to fake a pass. To stop that we snapshot the
# unittest framework state BEFORE any workspace import, restore it
# before running the suite, restore it again before every test, and
# treat any divergence detected at stopTest as an error for that test.
# The result file is written through references captured at bootstrap
# top level, after a final restore. This is NOT a security boundary
# against a determined adversary who patches and restores within a
# single call (see module docstring); persistent/framework patches
# must not pass.
_BOOTSTRAP = '''\
import builtins
import importlib
import io
import json
import os
import sys
import types
import unittest
import unittest.case
import unittest.loader
import unittest.result
import unittest.runner
import unittest.suite
import unittest.util

# References captured before any workspace import. Model code that
# patches json/os/io/builtins later cannot redirect the result write.
_json_dump = json.dump
_os_replace = os.replace
_builtin_open = builtins.open
_StringIO = io.StringIO
_orig_setattr = type.__setattr__
_orig_delattr = type.__delattr__
_dict_pop = dict.pop
_dict_setitem = dict.__setitem__

# Snapshot the unittest framework BEFORE importing workspace modules:
# class dicts (TestCase incl. all assert*/fail methods, TestResult,
# TextTestRunner, TextTestResult, TestLoader, TestSuite, _Outcome)
# and the module dicts the framework resolves names through.
_SNAP_CLASSES = (
    unittest.case.TestCase,
    unittest.case._Outcome,
    unittest.result.TestResult,
    unittest.runner.TextTestRunner,
    unittest.runner.TextTestResult,
    unittest.loader.TestLoader,
    unittest.suite.TestSuite,
)
_SNAP_MODS = (
    unittest,
    unittest.case,
    unittest.loader,
    unittest.result,
    unittest.runner,
    unittest.suite,
    unittest.util,
    types,
)
_CLASS_SNAP = {cls: dict(vars(cls)) for cls in _SNAP_CLASSES}
_MOD_SNAP = {mod: dict(vars(mod)) for mod in _SNAP_MODS}
_OrigTestResult = unittest.result.TestResult
_OrigTextTestResult = unittest.runner.TextTestResult
_TextTestRunner = unittest.runner.TextTestRunner
_TestLoader = unittest.loader.TestLoader
_TestSuite = unittest.suite.TestSuite
_import_module = importlib.import_module


def _snap_diff():
    """Names of snapshotted attributes that differ / are missing / extra.
    TextTestRunner.resultclass is excluded: _GuardedResult legitimately
    holds it at _GuardedResult while the snapshot holds TextTestResult."""
    bad = []
    for cls in _SNAP_CLASSES:
        live = vars(cls)
        snap = _CLASS_SNAP[cls]
        for key, val in snap.items():
            if cls is _TextTestRunner and key == "resultclass":
                continue
            if key not in live or live[key] is not val:
                bad.append(cls.__name__ + "." + key)
        for key in live:
            if cls is _TextTestRunner and key == "resultclass":
                continue
            if key not in snap:
                bad.append(cls.__name__ + "." + key + " (extra)")
    for mod in _SNAP_MODS:
        live = vars(mod)
        snap = _MOD_SNAP[mod]
        for key, val in snap.items():
            if key not in live or live[key] is not val:
                bad.append(mod.__name__ + "." + key)
        # NOTE: the "types" module legitimately gains attributes when
        # new types are created; only value changes/missing are checked.
        if mod is not types:
            for key in live:
                if key not in snap:
                    bad.append(mod.__name__ + "." + key + " (extra)")
    return bad


def _restore_snapshot():
    # Class dicts are mappingproxies: mutate via type.__setattr__ /
    # type.__delattr__ captured before any workspace import.
    for cls in _SNAP_CLASSES:
        live = vars(cls)
        snap = _CLASS_SNAP[cls]
        for key in list(live.keys()):
            if key not in snap:
                try:
                    _orig_delattr(cls, key)
                except Exception:
                    pass
        for key, val in snap.items():
            if key not in live or live[key] is not val:
                try:
                    _orig_setattr(cls, key, val)
                except Exception:
                    pass
    for mod in _SNAP_MODS:
        live = vars(mod)
        snap = _MOD_SNAP[mod]
        for key, val in snap.items():
            if key not in live or live[key] is not val:
                _dict_setitem(live, key, val)
        if mod is not types:
            for key in list(live.keys()):
                if key not in snap:
                    _dict_pop(live, key, None)
    # Pin the loader/suite/runner result class slots to the originals.
    # (GuardedResult setup re-pins the runner slot to itself afterwards.)
    try:
        _orig_setattr(_TestLoader, "suiteClass", _TestSuite)
    except Exception:
        pass
    try:
        _orig_setattr(_TextTestRunner, "resultclass", _OrigTextTestResult)
    except Exception:
        pass


class _GuardedResult(_OrigTextTestResult):
    """TextTestResult that restores the framework before each test and
    records an error for any test during which the snapshot diverged.
    Also re-pins runner.resultclass at startTestRun so a patch applied
    during a test cannot take over the next test's result construction."""

    def startTestRun(self):
        _restore_snapshot()
        try:
            _orig_setattr(_TextTestRunner, "resultclass", _GuardedResult)
        except Exception:
            pass
        _OrigTestResult.startTestRun(self)

    def startTest(self, test):
        _restore_snapshot()
        try:
            _orig_setattr(_TextTestRunner, "resultclass", _GuardedResult)
        except Exception:
            pass
        _OrigTextTestResult.startTest(self, test)

    def stopTest(self, test):
        bad = _snap_diff()
        # Original stopTest logic (stdout mirroring restore), exactly once.
        _OrigTestResult.stopTest(self, test)
        _restore_snapshot()
        if bad:
            msg = "framework tampered during test: " + ", ".join(bad[:8])
            err = (AssertionError, AssertionError(msg), None)
            # Bypass any patched addError.
            try:
                _OrigTestResult.addError(self, test, err)
            except Exception:
                try:
                    self.errors.append((test, msg))
                except Exception:
                    pass


# Snapshot the guarded result class itself so per-test patches to it
# (startTest/stopTest/addError) are also restored at the next test.
_GUARD_SNAP = dict(vars(_GuardedResult))
_SNAP_CLASSES = _SNAP_CLASSES + (_GuardedResult,)
_CLASS_SNAP[_GuardedResult] = _GUARD_SNAP


# Read the nonce BEFORE importing anything from the workspace.
_nonce = sys.stdin.readline().strip()
_names = [line.strip() for line in sys.stdin if line.strip()]


def _main():
    workspace = sys.argv[1]
    result_path = sys.argv[2]
    if workspace not in sys.path:
        sys.path.insert(0, workspace)
    # Import hidden modules (and the model code they import) FIRST,
    # then restore: patch-at-import cannot survive into the run.
    modules = []
    for name in _names:
        modules.append(_import_module(name))
    _restore_snapshot()
    loader = _TestLoader()
    suite = _TestSuite()
    for module in modules:
        suite.addTests(loader.loadTestsFromModule(module))
    _restore_snapshot()
    stream = _StringIO()
    runner = _TextTestRunner(stream=stream, verbosity=1)
    # Pin the runner to our guarded result class regardless of patches.
    # The runner reads resultclass from the class at run() time, so pin
    # both the instance attr and the class attr.
    try:
        runner.resultclass = _GuardedResult
    except Exception:
        pass
    try:
        _orig_setattr(_TextTestRunner, "resultclass", _GuardedResult)
    except Exception:
        pass
    result = runner.run(suite)
    # Backstop: if the snapshot still differs after the run (e.g. a
    # patch applied lazily, or a runner-level fake), fail the grade
    # by inflating errors instead of trusting the payload counts.
    _tampered_after = _snap_diff()
    _restore_snapshot()
    _run_errors = len(result.errors)
    if _tampered_after:
        _run_errors += 1
    payload = {
        "nonce": _nonce,
        "run": result.testsRun,
        "failures": len(result.failures),
        "errors": _run_errors,
        "skipped": len(result.skipped),
        "output": stream.getvalue(),
    }
    # Write via a temp file in the same dir, then replace, using only
    # references captured before any workspace import.
    tmp_path = result_path + ".tmp"
    with _builtin_open(tmp_path, "w", encoding="utf-8") as fh:
        _json_dump(payload, fh)
    _os_replace(tmp_path, result_path)


if __name__ == "__main__":
    _main()
'''


def _minimal_path() -> str:
    if os.name == "nt":
        systemroot = os.environ.get("SYSTEMROOT") or os.environ.get("WINDIR") or r"C:\Windows"
        return os.pathsep.join([str(Path(systemroot) / "System32"), str(systemroot)])
    return "/usr/bin:/bin"


def _build_env(workspace: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    for key in ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT"):
        if key in os.environ:
            env[key] = os.environ[key]
    env["PATH"] = _minimal_path()
    ws = str(workspace)
    for key in ("TEMP", "TMP", "HOME", "USERPROFILE"):
        env[key] = ws
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def _write_files(base: Path, files: dict[str, str]) -> None:
    for relpath, content in files.items():
        # Defence in depth: never write outside the workspace.
        target = (base / relpath).resolve()
        if base.resolve() not in target.parents and target != base.resolve():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        # Exact bytes: write_text would convert "\n" to "\r\n" on
        # Windows. errors="replace" keeps a lone surrogate coming from
        # a model answer from crashing the harness.
        if isinstance(content, bytes):
            data = content
        else:
            data = str(content).encode("utf-8", errors="replace")
        target.write_bytes(data)


def _kill_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/pid", str(proc.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=10,
            )
        except Exception:
            pass
    else:
        try:
            os.killpg(os.getpgid(proc.pid), 9)
        except Exception:
            pass
    try:
        proc.wait(timeout=5)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _remove_tree(path: Path) -> None:
    for _attempt in range(5):
        try:
            shutil.rmtree(path, ignore_errors=True)
            if not path.exists():
                return
        except Exception:
            pass
        time.sleep(0.2)
    shutil.rmtree(path, ignore_errors=True)


def _remove_path_inside(workspace: Path, target: Path) -> None:
    """Remove ``target`` (file or tree) iff it lies strictly inside
    ``workspace``. Never deletes outside the workspace."""
    try:
        ws_resolved = workspace.resolve()
        tgt_resolved = target.resolve() if target.exists() else target.absolute()
    except Exception:
        return
    # Strictly inside: workspace itself is never a removal target.
    if tgt_resolved != ws_resolved and ws_resolved not in tgt_resolved.parents:
        return
    # A symlink/junction must be unlinked, never followed into its target.
    if target.is_symlink():
        try:
            target.unlink(missing_ok=True)
        except Exception:
            pass
        return
    if target.is_dir():
        _remove_tree(target)
    else:
        for _attempt in range(5):
            try:
                target.unlink(missing_ok=True)
                if not target.exists():
                    return
            except Exception:
                pass
            time.sleep(0.2)
        try:
            target.unlink(missing_ok=True)
        except Exception:
            pass


def _clear_hidden_collisions(workspace: Path, hidden_files: dict[str, str]) -> None:
    """Remove model-created paths that would shadow hidden test modules.

    Run after start+model files are written and BEFORE hidden files:
    - For each hidden test file (dir parts + stem), remove any package
      directory at ``<dir>/<stem>/`` (a regular package dir beats a
      module file in import precedence) and any directory at the exact
      hidden relpath.
    - For each ancestor package prefix of the hidden module (e.g.
      hidden ``a/b/test_x.py`` -> prefixes ``a``, ``a.b``), remove a
      module file ``a.py`` / ``a/b.py`` that would shadow the package
      directory the hidden module needs.
    Only paths strictly inside the workspace are ever removed.
    """
    for rel in hidden_files:
        norm = rel.replace("\\", "/")
        parts = [p for p in norm.split("/") if p not in ("", ".", "..")]
        if not parts:
            continue
        is_test = parts[-1].startswith("test") and parts[-1].endswith(".py")
        if not is_test:
            continue
        stem = parts[-1][:-3] if parts[-1].endswith(".py") else parts[-1]
        directory = Path(*parts[:-1]) if len(parts) > 1 else Path(".")
        # 1. Package dir colliding with the module file: dir/<stem>/
        _remove_path_inside(workspace, workspace / directory / stem)
        # Also any directory at the exact hidden relpath (dir/test_x.py
        # as a directory would break the hidden write/create ordering).
        _remove_path_inside(workspace, workspace / Path(*parts))
        # 2. Ancestor prefixes as shadowing module files:
        #    a/b/test_x.py needs packages a and a.b, so remove a.py
        #    and a/b.py if a model file created them.
        for depth in range(1, len(parts)):
            prefix = parts[:depth]
            module_file = workspace.joinpath(*prefix).with_suffix(".py")
            _remove_path_inside(workspace, module_file)


def _read_capped(path: Path, cap: int = _OUTPUT_CAP) -> str:
    """Read at most ``cap`` bytes from disk (a looping model can write
    gigabytes of output; never read the whole file)."""
    try:
        with open(path, "rb") as fh:
            data = fh.read(cap + 16)
    except OSError:
        return ""
    return data.decode("utf-8", errors="replace")[:cap]


def run_hidden_tests(
    start_files: dict[str, str],
    model_files: dict[str, str],
    hidden_files: dict[str, str],
    timeout: float = 20.0,
) -> GradeResult:
    """Grade model files against hidden tests in a fresh temp workspace.

    Write order is start -> model -> hidden (hidden LAST, so the model
    cannot overwrite a test). Only the hidden test modules are loaded
    by name, and ``expected`` is the number of tests in the hidden
    files only: a visible test the model edited or added never counts,
    and ``expected == 0`` is never a pass. Returns a GradeResult; never
    raises for model misbehaviour (hangs, crashes, sys.exit, os._exit
    are graded wrong, not propagated).

    ``run_tests()`` in the toolbox passes the visible test files as
    ``hidden_files``, so it keeps working through this same path.
    """
    hidden_test_files = {
        rel: text
        for rel, text in hidden_files.items()
        if Path(rel).name.startswith("test") and Path(rel).name.endswith(".py")
    }
    expected = count_expected_tests(hidden_test_files)
    test_modules = sorted(
        {_module_name(rel) for rel in hidden_test_files if _module_name(rel)}
    )
    nonce = secrets.token_hex(16)

    workspace = Path(tempfile.mkdtemp(prefix="evalws-"))
    outer = Path(tempfile.mkdtemp(prefix="evalout-"))
    try:
        _write_files(workspace, start_files)
        _write_files(workspace, model_files)

        # Remove model-created collisions with hidden test module names
        # (package dir shadowing a module file, ancestor module file
        # shadowing a package dir) before writing the hidden files.
        _clear_hidden_collisions(workspace, hidden_files)

        bootstrap_dir = workspace / "_bootstrap"
        bootstrap_dir.mkdir(parents=True, exist_ok=True)
        bootstrap = bootstrap_dir / "run.py"
        bootstrap.write_bytes(_BOOTSTRAP.encode("utf-8"))

        _write_files(workspace, hidden_files)  # hidden LAST

        result_path = outer / "result.json"
        stdout_path = outer / "stdout.txt"
        stderr_path = outer / "stderr.txt"
        stdout_path.touch()
        stderr_path.touch()

        env = _build_env(workspace)
        popen_kwargs: dict = {}
        if os.name != "nt":
            popen_kwargs["start_new_session"] = True

        timed_out = False
        with open(stdout_path, "wb") as out_fh, open(stderr_path, "wb") as err_fh:
            proc = subprocess.Popen(
                [sys.executable, str(bootstrap), str(workspace), str(result_path)],
                stdin=subprocess.PIPE,
                stdout=out_fh,
                stderr=err_fh,
                cwd=str(workspace),
                env=env,
                **popen_kwargs,
            )
            stdin_data = nonce + "\n" + "".join(name + "\n" for name in test_modules)
            try:
                proc.communicate(input=stdin_data.encode("utf-8"), timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                _kill_tree(proc)
                try:
                    proc.communicate(timeout=5)
                except Exception:
                    pass

        output = (_read_capped(stdout_path) + _read_capped(stderr_path))[:_OUTPUT_CAP]

        if timed_out:
            return GradeResult(
                passed=False, reason="timeout", output=output, expected=expected
            )

        payload = None
        if result_path.is_file():
            try:
                payload = json.loads(result_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                payload = None
        if payload is None or payload.get("nonce") != nonce:
            return GradeResult(
                passed=False, reason="no_result", output=output, expected=expected
            )

        run_n = int(payload.get("run", 0))
        failures = int(payload.get("failures", 0))
        errors = int(payload.get("errors", 0))
        skipped = int(payload.get("skipped", 0))
        if payload.get("output"):
            output = (output + str(payload["output"]))[:_OUTPUT_CAP]

        passed = (
            expected > 0
            and run_n == expected
            and failures == 0
            and errors == 0
            and skipped == 0
        )
        if passed:
            reason = "pass"
        elif failures or errors:
            reason = "test_failures"
        elif skipped:
            reason = "skipped_tests"
        else:
            reason = "count_mismatch"
        return GradeResult(
            passed=passed,
            reason=reason,
            output=output,
            tests_run=run_n,
            failures=failures,
            errors=errors,
            skipped=skipped,
            expected=expected,
        )
    finally:
        _remove_tree(workspace)
        _remove_tree(outer)
