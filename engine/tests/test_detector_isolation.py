"""Detector isolation (DECISIONS D40, docs/TESTING.md §1): detector code never touches the simulator or its seeds.

engine/ushma/boiler.py and engine/ushma/health.py must not
  (a) import `simulate` or any injector module, by any route: import statements (ast), importlib / __import__ /
      exec / eval, `sys.modules[...]`, `getattr(pkg, "simulate")`, attribute access `ushma.simulate`;
  (b) mention `eval_seed` or `.ushmashift`;
  (c) read an environment variable whose name contains SEED, or read the environment with a name this scan
      cannot see (a non-constant key), or use dotenv;
  (d) reference `load_fault_config`, `faults.yaml`, or the fault dataclasses exported by ushma.types for injection.
  Also (e): touch `.truth` of a SimulationRun, the ground-truth log a detector never receives (SPEC §7a).

`scan(path)` returns the set of violation kinds found in one file; the self-tests prove each kind is caught on
temporary files, so the guard cannot silently go blind. boiler.py is never skipped; health.py is skipped only
while it does not exist.

Deliberately NOT banned: the strings "simulated" (a required provenance literal), the kind names such as
"excess_air", FAULT_KINDS, TELEMETRY_COLUMNS, SAMPLE_INTERVAL_MIN, and a parameter called `seed`.
Note: SPEC §7a says a detector "needs types.py only: ..., the Fault classes". The task for this test bans the fault
classes in detector code; the two statements conflict, and this test follows the ban (see the report).
"""
import ast
import inspect
import re
from pathlib import Path

import pytest

from ushma import types as ushma_types

ENGINE_DIR = Path(__file__).resolve().parents[1] / "ushma"

# ---------------------------------------------------------------------------- what is banned
BANNED_MODULE_PARTS = frozenset({"simulate", "evalseed", "evaluate"})
DYNAMIC_IMPORT_MODULES = frozenset({"importlib", "runpy", "imp", "pkgutil"})
DYNAMIC_BUILTINS = frozenset({"__import__", "exec", "eval"})
ENV_NAMES = frozenset({"environ", "environb", "getenv", "getenvb"})
SIMULATE_STRING = re.compile(r"(?:.*[./\\])?simulate(?:\.py)?")           # "simulate", "ushma.simulate", "x/simulate.py"
FAULT_NAME_WORDS = frozenset({"FaultConfig"})                              # plus every *Fault class of ushma.types
AST_ONLY_NAMES = frozenset({"Fault", "Range"})   # Range = a draw range of config/faults.yaml; exact identifier only,
                                                 # never text-scanned, so the word "range" and range() stay legal
TEXT_PATTERNS = {
    "eval_seed": re.compile(r"eval_?seed", re.IGNORECASE),
    "ushmashift_dir": re.compile(r"\.ushmashift", re.IGNORECASE),
    "fault_loader": re.compile(r"\bload_fault_config\b"),
    "faults_yaml": re.compile(r"faults\.ya?ml", re.IGNORECASE),
}


def injection_class_names() -> frozenset[str]:
    """The fault dataclasses and their config, looked up in the public contract file, not typed here."""
    names = {n for n, obj in inspect.getmembers(ushma_types, inspect.isclass)
             if n.endswith("Fault") or n == "FaultConfig"}
    return frozenset(names | FAULT_NAME_WORDS)


ALL_KINDS = frozenset({
    "import_simulate", "import_injector", "dynamic_import", "simulate_reference",
    "eval_seed", "ushmashift_dir", "seed_env", "fault_loader", "faults_yaml", "fault_name", "reads_truth",
})


# ---------------------------------------------------------------------------- the scanner
def _is_banned_part(part: str) -> bool:
    return part in BANNED_MODULE_PARTS or "inject" in part.lower()


def _module_kinds(dotted: str) -> set[str]:
    parts = [p for p in dotted.split(".") if p]
    kinds: set[str] = set()
    if "simulate" in parts:
        kinds.add("import_simulate")
    if any(_is_banned_part(p) and p != "simulate" for p in parts):
        kinds.add("import_injector")
    if parts and parts[0] in DYNAMIC_IMPORT_MODULES:
        kinds.add("dynamic_import")
    return kinds


def _import_kinds(tree: ast.AST) -> set[str]:
    kinds: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                kinds |= _module_kinds(alias.name)
                if alias.name.split(".")[0] == "dotenv":
                    kinds.add("seed_env")
        elif isinstance(node, ast.ImportFrom):
            kinds |= _module_kinds(node.module or "")
            for alias in node.names:                       # from ushma import simulate / from . import simulate
                kinds |= _module_kinds(alias.name)
            if (node.module or "").split(".")[0] == "dotenv":
                kinds.add("seed_env")
        elif isinstance(node, ast.Name) and node.id in DYNAMIC_BUILTINS:
            kinds.add("dynamic_import")
    return kinds


def _name_kinds(tree: ast.AST) -> set[str]:
    kinds: set[str] = set()
    fault_names = injection_class_names()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            ident = node.id
        elif isinstance(node, ast.Attribute):
            ident = node.attr
            if ident == "truth":
                kinds.add("reads_truth")
        elif isinstance(node, ast.alias):
            ident = node.name.split(".")[-1]
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if SIMULATE_STRING.fullmatch(node.value):
                kinds.add("simulate_reference")
            if node.value == "truth":
                kinds.add("reads_truth")                    # getattr(run, "truth")
            if node.value in ENV_NAMES:
                kinds.add("seed_env")                       # getattr(os, "environ"): a key this scan cannot see
            if node.value in AST_ONLY_NAMES or node.value in fault_names:
                kinds.add("fault_name")                     # quoted annotation
            continue
        else:
            continue
        if ident == "simulate":
            kinds.add("simulate_reference")
        if ident in AST_ONLY_NAMES or ident in fault_names:
            kinds.add("fault_name")
    return kinds


def _env_kinds(tree: ast.AST) -> set[str]:
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    kinds: set[str] = set()

    def key_of(node: ast.AST):
        parent = parents.get(node)
        if isinstance(parent, ast.Subscript) and parent.value is node:           # os.environ["K"]
            return parent.slice
        if isinstance(parent, ast.Call) and parent.func is node:                 # os.getenv("K"), getenv("K")
            return parent.args[0] if parent.args else None
        if isinstance(parent, ast.Attribute) and parent.value is node:           # os.environ.get("K")
            grand = parents.get(parent)
            if isinstance(grand, ast.Call) and grand.func is parent and parent.attr in {"get", "pop", "setdefault"}:
                return grand.args[0] if grand.args else None
        return None

    for node in ast.walk(tree):
        ident = node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else None
        if ident not in ENV_NAMES:
            continue
        key = key_of(node)
        if isinstance(key, ast.Constant) and isinstance(key.value, str):
            if "seed" in key.value.lower():
                kinds.add("seed_env")
        else:
            kinds.add("seed_env")      # key not visible (loop, dict(os.environ), variable): cannot prove it is not a seed
    return kinds


def _text_kinds(source: str) -> set[str]:
    kinds = {kind for kind, pattern in TEXT_PATTERNS.items() if pattern.search(source)}
    for name in injection_class_names():
        if re.search(rf"\b{re.escape(name)}\b", source):
            kinds.add("fault_name")
    return kinds


def scan(path) -> set[str]:
    """Violation kinds found in the Python file at `path` (empty set = clean). Raises FileNotFoundError / SyntaxError."""
    source = Path(path).read_text(encoding="utf-8")
    tree = ast.parse(source)
    return _import_kinds(tree) | _name_kinds(tree) | _env_kinds(tree) | _text_kinds(source)


# ---------------------------------------------------------------------------- the real modules
@pytest.mark.parametrize("module_name", ["boiler", "health"])
def test_detector_module_has_no_isolation_violation(module_name):
    path = ENGINE_DIR / f"{module_name}.py"
    if module_name == "boiler":
        assert path.is_file(), "engine/ushma/boiler.py must exist; this guard is never skipped for it"
    elif not path.is_file():
        pytest.skip("engine/ushma/health.py does not exist yet")
    violations = scan(path)
    assert violations == set(), f"{path.name} breaks detector isolation (D40): {sorted(violations)}"


def test_every_fault_dataclass_in_types_is_covered_by_the_ban():
    names = injection_class_names()
    for expected in ("ExcessAirFault", "CondensateDumpFault", "SteamTrapFault", "HxFoulingFault",
                     "BoilerFoulingFault", "BatchSlipFault", "FaultConfig"):
        assert expected in names, f"{expected} is no longer exported by ushma.types: update this guard"
    assert len(names) >= 7


# ---------------------------------------------------------------------------- self-tests: each violation is caught
CLEAN = '''\
"""Detector. Fault-free telemetry; never import simulate.py; the UshmaShift protocol keeps seeds out."""
import math
import os
from ushma.types import FAULT_KINDS, SAMPLE_INTERVAL_MIN, TELEMETRY_COLUMNS

PROVENANCE = "simulated"
KIND = "excess_air"


def detect(telemetry, seed: int = 0, home=os.environ["HOME"]):
    """seed is an explicit argument, as engine/CLAUDE.md requires."""
    return [KIND, FAULT_KINDS, SAMPLE_INTERVAL_MIN, TELEMETRY_COLUMNS, math.pi]
'''

VIOLATIONS = [
    # (a) imports of the simulator or an injector
    ("import_simulate", "import simulate\n"),
    ("import_simulate", "import ushma.simulate\n"),
    ("import_simulate", "import ushma.simulate as sim\n"),
    ("import_simulate", "from ushma import simulate\n"),
    ("import_simulate", "from ushma import simulate as sim\n"),
    ("import_simulate", "from ushma import boiler, simulate\n"),
    ("import_simulate", "from ushma.simulate import simulate\n"),
    ("import_simulate", "from . import simulate\n"),
    ("import_simulate", "from .simulate import simulate\n"),
    ("import_simulate", "from ..ushma import simulate\n"),
    ("import_injector", "from ushma import fault_injection\n"),
    ("import_injector", "import ushma.injectors\n"),
    ("import_injector", "from ushma.evalseed import read\n"),
    ("import_injector", "from ushma import evalseed\n"),
    ("dynamic_import", "import importlib\nm = importlib.import_module('ushma.' + 'sim' + 'ulate')\n"),
    ("dynamic_import", "from importlib import import_module\n"),
    ("dynamic_import", "m = __import__('ushma.simulate')\n"),
    ("dynamic_import", "exec('import ushma.simulate')\n"),
    ("dynamic_import", "eval('1')\n"),
    ("dynamic_import", "import runpy\n"),
    ("simulate_reference", "import sys\nm = sys.modules['ushma.simulate']\n"),
    ("simulate_reference", "import ushma\nm = getattr(ushma, 'simulate')\n"),
    ("simulate_reference", "import ushma\nrun = ushma.simulate.simulate\n"),
    ("simulate_reference", "name = 'simulate.py'\n"),
    ("simulate_reference", "name = 'engine/ushma/simulate.py'\n"),
    # (b) seed and seed-file mentions, in code, strings and comments
    ("eval_seed", "eval_seed = 1\n"),
    ("eval_seed", "# reads the EVAL_SEED\n"),
    ("eval_seed", "x = 'evalseed'\n"),
    ("ushmashift_dir", "p = '~/.ushmashift/seed.txt'\n"),
    ("ushmashift_dir", "# see .UshmaShift for the file\n"),
    # (c) environment variables
    ("seed_env", "import os\nx = os.environ['EVAL_SEED']\n"),
    ("seed_env", "import os\nx = os.environ['ushma_seed']\n"),
    ("seed_env", "import os\nx = os.environ.get('SEED')\n"),
    ("seed_env", "import os\nx = os.getenv('MY_SEED_X', '0')\n"),
    ("seed_env", "from os import getenv\nx = getenv('USHMA_SEED')\n"),
    ("seed_env", "from os import environ\nx = environ['SEED_A']\n"),
    ("seed_env", "import os as o\nx = o.environ['SEED']\n"),
    ("seed_env", "import os\nname = 'EVAL' + '_SEED'\nx = os.environ[name]\n"),
    ("seed_env", "import os\nx = dict(os.environ)\n"),
    ("seed_env", "import os\nfor k in os.environ:\n    pass\n"),
    ("seed_env", "import os\nx = getattr(os, 'environ')\n"),
    ("seed_env", "import dotenv\n"),
    ("seed_env", "from dotenv import load_dotenv\n"),
    # (d) fault configuration and injection types
    ("fault_loader", "from ushma.config import load_fault_config\n"),
    ("fault_loader", "x = config.load_fault_config()\n"),
    ("faults_yaml", "p = 'config/faults.yaml'\n"),
    ("faults_yaml", "# tuned against faults.yml\n"),
    ("fault_name", "from ushma.types import ExcessAirFault\n"),
    ("fault_name", "x = CondensateDumpFault(0, 1, 5.0)\n"),
    ("fault_name", "from ushma.types import SteamTrapFault\n"),
    ("fault_name", "import ushma.types as t\nx = t.HxFoulingFault\n"),
    ("fault_name", "def f(x: BoilerFoulingFault): ...\n"),
    ("fault_name", "def f(x: 'BatchSlipFault'): ...\n"),
    ("fault_name", "from ushma.types import FaultConfig\n"),
    ("fault_name", "from ushma.types import Fault\n"),
    ("fault_name", "import ushma.types as t\nx = t.Fault\n"),
    ("fault_name", "def f(x: 'Fault'): ...\n"),
    # (e) the ground-truth log
    ("reads_truth", "def f(run):\n    return run.truth\n"),
    ("reads_truth", "def f(run):\n    return getattr(run, 'truth')\n"),
]


@pytest.mark.parametrize("kind, source", VIOLATIONS, ids=[f"{k}-{i}" for i, (k, _) in enumerate(VIOLATIONS)])
def test_scan_catches_each_violation(tmp_path, kind, source):
    path = tmp_path / "bad.py"
    path.write_text(source, encoding="utf-8")
    assert kind in scan(path), f"scan() missed {kind!r} in:\n{source}"


def test_the_self_tests_cover_every_violation_kind():
    assert {kind for kind, _ in VIOLATIONS} == set(ALL_KINDS)


def test_scan_passes_a_clean_detector_file(tmp_path):
    # negative control: "simulated", kind strings, FAULT_KINDS, a `seed` parameter, prose that mentions simulate.py,
    # and a constant non-SEED environment key are all legitimate in detector code
    path = tmp_path / "clean.py"
    path.write_text(CLEAN, encoding="utf-8")
    assert scan(path) == set()


def test_scan_allows_the_builtin_range_and_the_word_range(tmp_path):
    path = tmp_path / "rng.py"
    path.write_text('"""Fault range of the telemetry."""\nx = [i for i in range(3)]\ny = "range"\n', encoding="utf-8")
    assert scan(path) == set()


def test_scan_ignores_the_provenance_word_simulated(tmp_path):
    path = tmp_path / "prov.py"
    path.write_text('Provenance = "simulated"\nTAG = ("measured", "simulated")\n', encoding="utf-8")
    assert scan(path) == set()


def test_scan_does_not_flag_a_function_parameter_named_seed(tmp_path):
    path = tmp_path / "seedarg.py"
    path.write_text("def f(telemetry, seed: int | None = None):\n    return seed\n", encoding="utf-8")
    assert scan(path) == set()


def test_scan_reports_several_kinds_at_once(tmp_path):
    path = tmp_path / "multi.py"
    path.write_text("import os\nfrom ushma import simulate\nx = os.getenv('SEED')\nfrom ushma.config import load_fault_config\n",
                    encoding="utf-8")
    assert {"import_simulate", "seed_env", "fault_loader"} <= scan(path)


def test_scan_of_a_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        scan(tmp_path / "nope.py")
