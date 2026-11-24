"""The 30-day final evaluation harness (PROJECT section 8, PLAN Phase 7, D23, D40).

    python eval/run.py --seed-file <path> [--runs K] [--days 30] [--out eval/reports/<name>.json]
    python eval/run.py --dev [--runs K]        # dev seed from config/eval.yaml; every output line says so
    python eval/run.py --selfcheck             # proves no seed value reaches stdout, the JSON or an error message

WHAT IT MEASURES (K independent sub-runs, each over `--days` days; K = 20 by default)
  (a) Dispatcher vs the two baselines (SPEC 8). Each day gets its own generated batch plan (simulate.generate_batch_plan,
      day seed), optionally a seeded batch slip (simulate.delay_batches), is compiled once (recipes.compile_day) and built
      into ONE DispatchInput (dispatch.build_input) that all three strategies solve: dispatch.solve, baseline_no_heat_pump,
      baseline_run_on_demand. So the demand is identical per day by construction (checked, and counted if it ever differs).
      Reported as paired daily differences, "baseline minus dispatcher", in three SEPARATE columns (invariant 2):
      rupees saved, fuel GJ saved, heat-pump electricity kWh added (+ peak kVA added). Nothing is netted into one energy
      number, and no kWh or location-based CO2 saving is claimed: against run-on-demand the dispatcher saves rupees by
      choosing WHEN to run, not by using less electricity. A day where the dispatcher loses is kept and counted; an
      infeasible day is listed, not skipped silently.
  (b) Detectors. The public simulate() with faults=None (it DRAWS faults from the sub-seed) for `--days` days, then
      boiler.detect_waste_events and health.predict_cleaning called exactly as eval/dev_score.py calls them (the scoring
      functions are imported from it, so there is one definition). Precision and recall per fault kind by window overlap,
      false alarms per 30 days, fouling lead time (days from first predicted/overdue flag to the cleaning in the log).
      The ground-truth log (run.truth) is read ONLY by the scoring code in this file and dev_score.py; detectors get
      the telemetry dict and nothing else.
  (c) M&V (SPEC 10, D43). The same simulated days, in time order: the first `--mv-fit-days` (default: the config minimum,
      14) are the baseline period, the next `--mv-heldout-days` (6) are held out, the rest are the reporting period.
      Baseline-period fuel = the no-heat-pump strategy's fuel_gj; reporting-period metered fuel = the dispatcher plan's
      fuel_gj. regressors: kg fabric and compiled heat GJ of the day (CompiledDay). ushma.mv.fit_baseline gives CV(RMSE),
      whether the fit was accepted (status "ok"), and ushma.mv.verify_savings the estimated saving with its 90 % interval.
      The TRUE saving is the sum over the reporting days of (no-heat-pump fuel - dispatcher fuel), known because both
      strategies were solved on the same day. Reported: estimate, interval, truth, error, and whether the interval holds
      the truth (over K runs this is an empirical coverage rate; 0.9 would be the nominal level).

SEEDS
  The master seed is read from the seed file with pathlib (decimal digits are used as an integer, any other text is hashed
  with SHA-256 into one), or, with --dev, is dev_seed of config/eval.yaml. It is never printed, never written to any output,
  log, report or exception message: every text goes through scrub(), which replaces each registered seed string (master,
  sub-seeds, day seeds) by "[seed]", and the finished JSON and stdout text are checked once more before they are written.
  Derivation (random.Random is the Mersenne Twister; getrandbits is stable across Python 3 versions):
      sub_seed[i]  = random.Random(master).getrandbits(62), i-th draw, i = 0..K-1     (K independent runs; first draws do not
                                                                                          change when K grows)
      per sub-run  = random.Random(sub_seed[i]); draw order: sim_seed (fault draw), meter-noise seed, then for each day
                     (plan_seed, slip_seed). A day's plan and slips come only from its own two seeds.
  No seed or sub-seed value is written to the report, so the report cannot be used to recover the faults of a run.

DESIGN CHOICES AND LIMITS (these belong in the write-up's limitations)
  1. NOT BLIND. One developer wrote injector and detectors (D23, D41); the isolation is by agent contexts, a reading ban and
     a tag, not by independent authors. The harness refuses to run (non-dev) if boiler.py, health.py or config/detectors.yaml
     differ from the tag `detectors-frozen`, and records both commit hashes.
  2. The detector part repeats ONE batch plan every day (simulate() does so by design); only the fault draw changes between
     runs. The default plan is the reference plan the detectors were tuned on (--detector-plan generated draws a new one
     per run, a harder test).
  3. Scores come from K x (about 1-3) fault draws per run on a no-noise simulator (SPEC 7a). Small counts: precision and
     recall are undefined where nothing was detected or logged (stored as null, excluded from median and P10-P90, n_valid
     says how many runs entered); pooled micro-averages over all K runs are given next to them.
  4. Fault kinds follow SPEC 7a: dump and steam trap are one detected kind ("condensate"). Boiler fouling is scored as a
     trend (health.py), not as an event. The cleaning cost is a PLACEHOLDER (dev_score.CLEANING_COST_RS, assumption, TODO
     verify) because config has none. "Cleaning-day error" = predicted payback day minus the cleaning day of the log; the
     simulator cleans on a drawn day, not when cleaning pays, so it is a consistency figure, not an accuracy.
  5. Batch slips in (a) use harness parameters (probability per day, 1 to N batches, delay from config/scenarios.yaml
     request_limits.delay_min), all assumptions, listed in the report. A slip that makes two batches overlap on a machine is
     redrawn up to 5 times, then the day runs unslipped (counted as slips_rejected).
  6. Prices, tariff, plant and Stage 2 recovery are the config values (annual-average season): the dispatcher results hold for
     this one plant and tariff, with no price or demand forecast error. Ground truth for (a) is the same days, so there is no
     simulation-vs-reality gap to measure.
  7. M&V uses a noise-free meter by default (--meter-noise-pct 0): the fit is then almost exact and CV(RMSE) near zero, which
     says the regression form holds on these days, NOT that a real meter would pass. A noise level is a decision for the user.
     Coverage and the interval assume independent constant-variance daily noise (D43). Fuel only; rupees and kWh are not
     computed by ushma.mv (SPEC 10). generate_batch_plan hits the daily tonnage exactly, so kg fabric is constant across days and
     mv.py drops it (note in per_run_notes); the production normalisation is not exercised, only the heat regressor.
  8. Peak kVA is the plan's own figure; CO2 is not reported (invariant 2, location-based CO2 from time-shifting).
  9. Runs are sequential and deterministic: the same seed file, code and config give a byte-identical JSON.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime
import hashlib
import io
import json
import math
import os
import platform
import random
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "engine"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from ushma import boiler, config, dispatch, health, mv, planner, recipes, simulate   # noqa: E402
from ushma import tariff as tariff_mod                                               # noqa: E402
from ushma.units import KWH_PER_GJ, MINUTES_PER_DAY, gcv_mj_per_kg                   # noqa: E402

import dev_score                                                                     # noqa: E402

DEV_TAG = dev_score.TAG                       # "dev seed, not the evaluation"
FROZEN_TAG = "detectors-frozen"
DETECTOR_FILES = ("engine/ushma/boiler.py", "engine/ushma/health.py")
EXTRA_FROZEN_FILES = ("config/detectors.yaml",)          # thresholds are tuning too
REPORTS_DIR = REPO / "eval" / "reports"
DEFAULT_SEED_FILE = Path(os.environ.get("USERPROFILE") or Path.home()) / ".ushmashift" / "eval_seed.txt"
SEED_BITS = 62
TIE_RS = 0.01                                 # a day counts as lost only if the dispatcher costs more than one paisa extra
MAX_SLIP_TRIES = 5
KINDS = ("excess_air", "condensate", "hx_fouling", "batch_slip")
BASELINES = ("no_hp", "run_on_demand")
COMPARE = {"no_hp": "no heat pump (boiler only)", "run_on_demand": "heat pump whenever needed (run on demand)"}


class HarnessError(Exception):
    """A refusal or a failure with a plain-words message (never contains a seed)."""


# ------------------------------------------------------------------ output that cannot carry a seed
_SECRETS: set[str] = set()
_DEV = False


def register_secret(value: object) -> None:
    text = str(value)
    if text:
        _SECRETS.add(text)


def scrub(text: str) -> str:
    for secret in sorted(_SECRETS, key=len, reverse=True):
        text = text.replace(secret, "[seed]")
    return text


def emit(text: str = "", *, err: bool = False) -> None:
    """Print through scrub(); in dev mode every line carries the dev label."""
    lines = scrub(text).split("\n")
    out = sys.stderr if err else sys.stdout
    for line in lines:
        print(f"[{DEV_TAG}] {line}" if _DEV else line, file=out)


def assert_no_secret(text: str, where: str) -> None:
    for secret in _SECRETS:
        if secret in text:
            raise HarnessError(f"refusing to write {where}: it contains seed material (value not shown)")


# ------------------------------------------------------------------ seeds
def read_seed_file(path: Path) -> int:
    try:
        text = path.read_text(encoding="utf-8-sig").strip()
    except FileNotFoundError:
        raise HarnessError(f"seed file not found: {path}. The evaluation seed is generated after the freeze (D40); "
                           f"use --dev for a development run.") from None
    except OSError:
        raise HarnessError(f"seed file could not be read: {path}") from None
    if not text:
        raise HarnessError(f"seed file is empty: {path}")
    register_secret(text)
    if text.isascii() and text.isdigit():
        master = int(text)
    else:
        master = int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest(), "big")
    register_secret(master)
    return master


def derive_sub_seeds(master: int, runs: int) -> list[int]:
    """K independent sub-seeds: the first K draws of random.Random(master).getrandbits(62)."""
    rng = random.Random(master)
    seeds = [rng.getrandbits(SEED_BITS) for _ in range(runs)]
    for s in seeds:
        register_secret(s)
    return seeds


def derive_streams(sub_seed: int, days: int) -> dict:
    """Seeds of one sub-run: fault draw, meter noise, and per day a plan seed and a slip seed."""
    rng = random.Random(sub_seed)
    streams = {"sim": rng.getrandbits(SEED_BITS), "noise": rng.getrandbits(SEED_BITS),
               "plan_det": rng.getrandbits(SEED_BITS), "days": [(rng.getrandbits(SEED_BITS), rng.getrandbits(SEED_BITS))
                                                                for _ in range(days)]}
    for v in (streams["sim"], streams["noise"], streams["plan_det"]):
        register_secret(v)
    for a, b in streams["days"]:
        register_secret(a)
        register_secret(b)
    return streams


# ------------------------------------------------------------------ statistics (plain Python)
def percentile(sorted_values: list[float], q: float) -> float:
    """Linear interpolation between order statistics (the numpy default): position (n-1) q/100."""
    n = len(sorted_values)
    if n == 1:
        return sorted_values[0]
    pos = (n - 1) * q / 100.0
    lo, hi = math.floor(pos), math.ceil(pos)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def summarise(values: list) -> dict:
    """median and P10-P90 of the finite entries; None entries (undefined in that run) are left out and counted."""
    vals = sorted(float(v) for v in values if v is not None and math.isfinite(v))
    if not vals:
        return {"n_valid": 0, "median": None, "p10": None, "p90": None, "min": None, "max": None}
    return {"n_valid": len(vals), "median": percentile(vals, 50), "p10": percentile(vals, 10),
            "p90": percentile(vals, 90), "min": vals[0], "max": vals[-1]}


def clean(value):
    """JSON-safe copy: NaN and infinity become None."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    return value


# ------------------------------------------------------------------ git checks
def git(*args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        raise HarnessError("git is not available; the harness needs it for the freeze checks") from None


def git_text(*args: str) -> str:
    r = git(*args)
    return r.stdout.strip() if r.returncode == 0 else ""


def out_path_problem(out: Path) -> str | None:
    """A non-dev report may only go to eval/reports/ or outside the repository altogether."""
    target = out.resolve()
    try:
        target.relative_to(REPO.resolve())
    except ValueError:
        return None
    try:
        target.relative_to(REPORTS_DIR.resolve())
        return None
    except ValueError:
        return f"output path {out} is inside the repository but not in eval/reports/; evaluation output may only go there"


def freeze_checks(dev: bool) -> dict:
    """Tag, detector files and working-tree checks. Raises HarnessError to refuse (non-dev); dev only warns."""
    info = {"detectors_frozen_commit": None, "detector_files_match_tag": None, "warnings": []}

    def fail(message: str) -> None:
        if dev:
            info["warnings"].append(message)
        else:
            raise HarnessError(message)

    if git("rev-parse", "-q", "--verify", f"refs/tags/{FROZEN_TAG}").returncode != 0:
        raise HarnessError(f"git tag {FROZEN_TAG} does not exist: the detectors are not frozen, so there is no evaluation to run")
    info["detectors_frozen_commit"] = git_text("rev-list", "-n", "1", FROZEN_TAG)
    paths = list(DETECTOR_FILES)
    committed = git("diff", "--quiet", FROZEN_TAG, "HEAD", "--", *paths).returncode == 0
    in_tree = git("diff", "--quiet", FROZEN_TAG, "--", *paths, *EXTRA_FROZEN_FILES).returncode == 0
    info["detector_files_match_tag"] = bool(committed and in_tree)
    if not committed:
        fail(f"boiler.py or health.py changed since the tag {FROZEN_TAG} (git diff {FROZEN_TAG} HEAD)")
    if not in_tree:
        fail(f"boiler.py, health.py or config/detectors.yaml differ from the tag {FROZEN_TAG} in the working tree")
    dirty = [line for line in git_text("status", "--porcelain", "--untracked-files=no", "--", "engine", "config", "eval").splitlines()
             if not line[3:].startswith("eval/reports/")]
    info["working_tree_dirty_files"] = len(dirty)
    if dirty:
        fail(f"{len(dirty)} tracked file(s) under engine/, config/ or eval/ have uncommitted changes; "
             f"the commit hash in the report would not describe what ran")
    return info


# ------------------------------------------------------------------ the evaluation context
class Context:
    def __init__(self, args: argparse.Namespace) -> None:
        self.plant = config.load_plant("plant_reference")
        self.recipes = config.load_recipes()
        self.tariff = config.load_tariff(self.plant.tariff_id)
        self.season = tariff_mod.ANNUAL_AVERAGE
        self.recovered_gj = planner.staged(self.plant, self.tariff, self.season).recovered_gj_per_day
        self.delay = config.load_scenario_config()["request_limits"]["delay_min"]
        self.mv_limits = config.load_mv_limits()
        self.detector_cfg = config.load_detector_config()
        self.reference_plan = config.load_batch_plan("batch_plan_reference")
        self.gcv_mj = gcv_mj_per_kg(self.plant.coal_gcv_kcal_per_kg)
        self.days = args.days
        self.slip_prob = args.slip_prob
        self.max_slipped = args.max_slipped_batches
        self.detector_plan = args.detector_plan
        self.meter_noise_pct = args.meter_noise_pct
        self.mv_fit_days = args.mv_fit_days or int(self.mv_limits["min_baseline_days"].value)
        self.mv_heldout_days = args.mv_heldout_days

    def parameters(self) -> dict:
        return {"season": self.season, "tariff_id": self.tariff.id, "plant_id": self.plant.id,
                "stage2_recovered_gj_per_day": self.recovered_gj,
                "slip_probability_per_day": self.slip_prob, "max_slipped_batches": self.max_slipped,
                "slip_delay_min_range_from_config": dict(self.delay),
                "slip_parameters_provenance": "assumption (harness choice), TODO verify",
                "detector_plan": self.detector_plan,
                "cleaning_cost_rs": dev_score.CLEANING_COST_RS, "cleaning_cost_provenance": "assumption (placeholder), TODO verify",
                "mv_fit_days": self.mv_fit_days, "mv_heldout_days": self.mv_heldout_days,
                "mv_cv_rmse_limit_pct": self.mv_limits["cv_rmse_max_pct"].value,
                "meter_noise_pct": self.meter_noise_pct,
                "tie_tolerance_rs": TIE_RS, "percentile_method": "linear interpolation, position (n-1)q/100"}


UNITS: dict[str, str] = {}


def put(metrics: dict, name: str, value, unit: str) -> None:
    UNITS.setdefault(name, unit)
    metrics[name] = value


# ------------------------------------------------------------------ (a) dispatcher days
def evaluate_day(ctx: Context, plan_seed: int, slip_seed: int) -> dict:
    """One day: batch plan, optional slip, compile, three strategies on the same DispatchInput."""
    try:
        plan = simulate.generate_batch_plan(ctx.plant, ctx.recipes, plan_seed, plan_id="eval_day")
        day = None
        slipped = 0
        rejected = 0
        rng = random.Random(slip_seed)
        if rng.random() < ctx.slip_prob:
            ids = sorted(b.id for b in plan.batches)
            for _ in range(MAX_SLIP_TRIES):
                chosen = rng.sample(ids, rng.randint(1, min(ctx.max_slipped, len(ids))))
                by = rng.randrange(int(ctx.delay["min"]), int(ctx.delay["max"]) + 1, int(ctx.delay["step"]))
                try:
                    day = recipes_compile(ctx, simulate.delay_batches(plan.batches, chosen, by))
                    slipped = 1
                    break
                except ValueError:
                    rejected += 1
        if day is None:
            day = recipes_compile(ctx, plan.batches)
    except ValueError as e:
        return {"excluded": f"plan or compile failed: {type(e).__name__}: {e}"}
    inp = dispatch.build_input(ctx.plant, ctx.tariff, day, ctx.recovered_gj, ctx.season)
    plans = {"dispatch": dispatch.solve(inp), "no_hp": dispatch.baseline_no_heat_pump(inp),
             "run_on_demand": dispatch.baseline_run_on_demand(inp)}
    rec = {"slipped": slipped, "slips_rejected": rejected, "status": {k: p.status for k, p in plans.items()},
           "kg_fabric": day.kg_fabric, "compiled_heat_gj": day.total_kwh_th / KWH_PER_GJ}
    bad = {k: p for k, p in plans.items() if p.totals is None}
    if bad:
        rec["infeasible"] = {k: p.message for k, p in bad.items()}
        return rec
    demands = [sum(s.demand_total_kw_th for s in p.slots) for p in plans.values()]
    rec["demand_mismatch"] = int(max(demands) - min(demands) > 1e-6 * max(1.0, max(demands)))
    rec["totals"] = {k: p.totals for k, p in plans.items()}
    return rec


def recipes_compile(ctx: Context, batches):
    return recipes.compile_day(batches, ctx.plant, ctx.recipes)


def dispatch_metrics(days: list[dict], metrics: dict, daily: dict) -> list[dict]:
    """Paired differences (baseline minus dispatcher) on the days all three strategies solved. Returns those day records."""
    ok = [d for d in days if "totals" in d]
    put(metrics, "days.evaluated", len(ok), "days")
    put(metrics, "days.excluded_plan_or_compile", sum(1 for d in days if "excluded" in d), "days")
    put(metrics, "days.infeasible_any_strategy", sum(1 for d in days if "infeasible" in d), "days")
    put(metrics, "days.dispatcher_fallback", sum(1 for d in ok if d["status"]["dispatch"] == "fallback"), "days")
    put(metrics, "days.with_slip", sum(d.get("slipped", 0) for d in days), "days")
    put(metrics, "days.slip_draws_rejected", sum(d.get("slips_rejected", 0) for d in days), "draws")
    put(metrics, "days.demand_mismatch_between_strategies", sum(d.get("demand_mismatch", 0) for d in ok), "days")
    for base in BASELINES:
        series = {
            f"vs_{base}.cost_saved_rs": [d["totals"][base].cost_rs - d["totals"]["dispatch"].cost_rs for d in ok],
            f"vs_{base}.fuel_saved_gj": [d["totals"][base].fuel_gj - d["totals"]["dispatch"].fuel_gj for d in ok],
            f"vs_{base}.hp_elec_added_kwh": [d["totals"]["dispatch"].hp_elec_kwh - d["totals"][base].hp_elec_kwh for d in ok],
            f"vs_{base}.peak_kva_added": [d["totals"]["dispatch"].peak_kva - d["totals"][base].peak_kva for d in ok],
        }
        units = {"cost_saved_rs": "rs/day", "fuel_saved_gj": "gj/day", "hp_elec_added_kwh": "kwh/day", "peak_kva_added": "kva"}
        for name, values in series.items():
            daily[name] = values
            unit = units[name.split(".")[1]]
            stats = summarise(values)
            put(metrics, f"{name}.daily_median", stats["median"], unit)
            put(metrics, f"{name}.daily_p10", stats["p10"], unit)
            put(metrics, f"{name}.daily_p90", stats["p90"], unit)
            put(metrics, f"{name}.sum_over_days", sum(values) if values else None, unit.replace("/day", ""))
        cost = series[f"vs_{base}.cost_saved_rs"]
        put(metrics, f"vs_{base}.days_dispatcher_costlier", sum(1 for v in cost if v < -TIE_RS), "days")
        put(metrics, f"vs_{base}.worst_day_cost_saved_rs", min(cost) if cost else None, "rs/day")
    return ok


# ------------------------------------------------------------------ (b) detectors
def detector_metrics(ctx: Context, streams: dict, metrics: dict) -> None:
    n_days = ctx.days
    plant = ctx.plant
    if ctx.detector_plan == "generated":
        plan = simulate.generate_batch_plan(plant, ctx.recipes, streams["plan_det"], plan_id="eval_detector_day")
    else:
        plan = ctx.reference_plan
    run = simulate.simulate(plant, plan, None, streams["sim"], n_days=n_days)
    events = boiler.detect_waste_events(run.telemetry)        # telemetry only: run.truth is never passed on
    truth = [(dev_score.FAMILY[simulate.fault_kind(f)], dev_score.truth_interval(f), f) for f in run.truth]
    false_alarms = 0
    for kind in KINDS:
        det = [e for e in events if dev_score.FAMILY[e.kind] == kind]
        log = [t for t in truth if t[0] == kind and t[1] is not None]
        tp = sum(1 for e in det if any(dev_score.overlaps((e.start_min, e.end_min), t[1]) for t in log))
        hit = sum(1 for t in log if any(dev_score.overlaps((e.start_min, e.end_min), t[1]) for e in det))
        false_alarms += len(det) - tp
        put(metrics, f"detector.{kind}.events", len(det), "events")
        put(metrics, f"detector.{kind}.faults_in_log", len(log), "faults")
        put(metrics, f"detector.{kind}.true_positive_events", tp, "events")
        put(metrics, f"detector.{kind}.faults_hit", hit, "faults")
        put(metrics, f"detector.{kind}.precision", tp / len(det) if det else None, "frac")
        put(metrics, f"detector.{kind}.recall", hit / len(log) if log else None, "frac")
    put(metrics, "detector.false_alarm_events", false_alarms, "events")
    put(metrics, "detector.false_alarms_per_30_days", false_alarms * 30.0 / n_days, "events/30 days")

    fouling = [t for t in truth if t[0] == "boiler_fouling"]
    gj_day = dev_score.fuel_gj_per_day(run.telemetry, ctx.gcv_mj)
    forecasts = []        # one forecast per day-end, from the telemetry prefix, as dev_score does per fault
    for day in range(1, n_days + 1):
        prefix = {k: v[: day * MINUTES_PER_DAY] for k, v in run.telemetry.items()}
        forecasts.append(health.predict_cleaning(
            prefix, fuel_gj_per_day=gj_day, boiler_eff_frac=plant.boiler_eff_base, gcv_mj_per_kg=ctx.gcv_mj,
            coal_rs_per_kg=plant.coal_rs_per_kg, cleaning_cost_rs=dev_score.CLEANING_COST_RS,
            stack_rise_c_per_efficiency_pp=ctx.detector_cfg.stack_rise_c_per_efficiency_pp))
    flagged_state = ("predicted", "overdue")
    leads, errors, never = [], [], 0
    for _, _, fault in fouling:
        cleaning_day = fault.end_min / MINUTES_PER_DAY
        first = next((d for d in range(1, n_days + 1) if d <= cleaning_day and forecasts[d - 1].state in flagged_state), None)
        if first is None:
            never += 1
            continue
        leads.append(cleaning_day - first)
        predicted = forecasts[first - 1].cleaning_day
        if predicted is not None:
            errors.append(predicted - cleaning_day)
    windows = [(f.start_min / MINUTES_PER_DAY, f.end_min / MINUTES_PER_DAY + 1.0) for _, _, f in fouling]
    stray = sum(1 for d in range(1, n_days + 1) if forecasts[d - 1].state in flagged_state
                and not any(a < d <= b for a, b in windows))
    med = lambda xs: sorted(xs)[len(xs) // 2] if xs else None        # noqa: E731  (same convention as dev_score)
    put(metrics, "fouling.faults_in_log", len(fouling), "faults")
    put(metrics, "fouling.flagged_before_cleaning", len(leads), "faults")
    put(metrics, "fouling.never_flagged", never, "faults")
    put(metrics, "fouling.recall", len(leads) / len(fouling) if fouling else None, "frac")
    put(metrics, "fouling.lead_time_days_median", med(leads), "days")
    put(metrics, "fouling.lead_time_days_min", min(leads) if leads else None, "days")
    put(metrics, "fouling.cleaning_day_error_days_median", med(errors), "days")
    put(metrics, "fouling.flag_days_outside_fouling_per_30_days", stray * 30.0 / n_days, "days/30 days")


# ------------------------------------------------------------------ (c) M&V
def mv_metrics(ctx: Context, ok_days: list[dict], streams: dict, metrics: dict, notes: dict) -> None:
    n_fit, n_held = ctx.mv_fit_days, ctx.mv_heldout_days
    n_rep = len(ok_days) - n_fit - n_held
    names = ["n_fit_days", "n_heldout_days", "n_reporting_days", "cv_rmse_pct", "fit_accepted", "estimated_fuel_saved_gj",
             "interval_low_gj", "interval_high_gj", "interval_width_gj", "true_fuel_saved_gj", "error_gj", "error_pct_of_true", "true_inside_interval"]
    units = ["days", "days", "days", "%", "0/1", "gj", "gj", "gj", "gj", "gj", "gj", "%", "0/1"]
    for n, u in zip(names, units):
        put(metrics, f"mv.{n}", None, u)
    if n_rep < 1:
        notes["mv"] = f"skipped: {len(ok_days)} valid days are fewer than {n_fit} fit + {n_held} held out + 1 reporting"
        return
    rng = random.Random(streams["noise"])
    noise = (lambda x: x * (1.0 + rng.gauss(0.0, ctx.meter_noise_pct / 100.0))) if ctx.meter_noise_pct > 0 else (lambda x: x)
    fit_d, held_d, rep_d = ok_days[:n_fit], ok_days[n_fit:n_fit + n_held], ok_days[n_fit + n_held:]
    col = lambda ds, key: [d[key] for d in ds]                                                    # noqa: E731
    fuel = lambda ds, strategy: [noise(d["totals"][strategy].fuel_gj) for d in ds]               # noqa: E731
    fit = mv.fit_baseline(col(fit_d, "kg_fabric"), col(fit_d, "compiled_heat_gj"), fuel(fit_d, "no_hp"),
                          heldout_kg_fabric=col(held_d, "kg_fabric"), heldout_compiled_heat_gj=col(held_d, "compiled_heat_gj"),
                          heldout_fuel_gj_per_day=fuel(held_d, "no_hp"), input_provenances=["simulated"])
    report = mv.verify_savings(fit, col(rep_d, "kg_fabric"), col(rep_d, "compiled_heat_gj"), fuel(rep_d, "dispatch"),
                               input_provenances=["simulated"])
    true_gj = sum(d["totals"]["no_hp"].fuel_gj - d["totals"]["dispatch"].fuel_gj for d in rep_d)
    notes["mv"] = {"fit_status": fit.status, "fit_reason": fit.reason, "fit_note": fit.note,
                   "savings_status": report.status, "savings_reason": report.reason}
    metrics.update({"mv.n_fit_days": fit.n_baseline_days, "mv.n_heldout_days": fit.n_heldout_days,
                    "mv.n_reporting_days": report.n_reporting_days, "mv.cv_rmse_pct": fit.cv_rmse_pct,
                    "mv.fit_accepted": 1.0 if fit.status == "ok" else 0.0, "mv.true_fuel_saved_gj": true_gj})
    if report.status == "ok":
        est = report.fuel_saved_gj
        metrics.update({"mv.estimated_fuel_saved_gj": est, "mv.interval_low_gj": report.fuel_saved_low_gj,
                        "mv.interval_high_gj": report.fuel_saved_high_gj,
                        "mv.interval_width_gj": report.fuel_saved_high_gj - report.fuel_saved_low_gj, "mv.error_gj": est - true_gj,
                        "mv.error_pct_of_true": (est - true_gj) / true_gj * 100.0 if true_gj else None,
                        "mv.true_inside_interval": 1.0 if report.fuel_saved_low_gj <= true_gj <= report.fuel_saved_high_gj else 0.0})


# ------------------------------------------------------------------ one sub-run and the whole evaluation
def run_one(ctx: Context, sub_seed: int) -> dict:
    streams = derive_streams(sub_seed, ctx.days)
    metrics: dict = {}
    daily: dict = {}
    notes: dict = {}
    days = [evaluate_day(ctx, p, s) for p, s in streams["days"]]
    ok_days = dispatch_metrics(days, metrics, daily)
    notes["excluded_days"] = [{"day": i, "reason": d["excluded"]} for i, d in enumerate(days) if "excluded" in d]
    notes["infeasible_days"] = [{"day": i, "strategies": d["infeasible"]} for i, d in enumerate(days) if "infeasible" in d]
    detector_metrics(ctx, streams, metrics)
    mv_metrics(ctx, ok_days, streams, metrics, notes)
    return {"metrics": metrics, "daily": daily, "notes": notes}


def aggregate(results: list[dict]) -> dict:
    names = list(results[0]["metrics"])
    metrics = {}
    for name in names:
        values = [r["metrics"][name] for r in results]
        metrics[name] = {"unit": UNITS.get(name, ""), "per_run": values, **summarise(values)}
    pooled_daily = {}
    for name in results[0]["daily"]:
        flat = [v for r in results for v in r["daily"][name]]
        pooled_daily[name] = {"n_days": len(flat), "unit": UNITS.get(name + ".daily_median", ""), **summarise(flat)}
    pooled = {}
    for kind in KINDS:
        s = lambda key: sum(r["metrics"][f"detector.{kind}.{key}"] for r in results)       # noqa: E731
        ev, tp, nf, hit = s("events"), s("true_positive_events"), s("faults_in_log"), s("faults_hit")
        pooled[kind] = {"events": ev, "true_positive_events": tp, "faults_in_log": nf, "faults_hit": hit,
                        "precision": tp / ev if ev else None, "recall": hit / nf if nf else None}
    fz = sum(r["metrics"]["fouling.faults_in_log"] for r in results)
    fl = sum(r["metrics"]["fouling.flagged_before_cleaning"] for r in results)
    pooled["boiler_fouling"] = {"faults_in_log": fz, "flagged_before_cleaning": fl, "recall": fl / fz if fz else None}
    cov = [r["metrics"]["mv.true_inside_interval"] for r in results if r["metrics"]["mv.true_inside_interval"] is not None]
    pooled["mv"] = {"runs_with_interval": len(cov), "interval_coverage": sum(cov) / len(cov) if cov else None,
                    "nominal_level": 0.9}
    return {"metrics": metrics, "pooled_daily": pooled_daily, "pooled_over_runs": pooled}


LIMITATIONS = [
    "Not a blind evaluation: one developer wrote the injector and the detectors (D23, D41); isolation is by agent contexts, "
    "a reading ban, the detectors-frozen tag and the seed kept outside the repository, not by independent authors.",
    "The simulator has no noise and no faults beyond SPEC 7a; detector scores say how the detectors do against this simulator only.",
    "Few faults per run: precision and recall are undefined in runs with nothing detected or logged (null); pooled values are given.",
    "The detector run repeats one batch plan every day; only the fault draw changes between runs (default plan: the reference plan).",
    "Cleaning cost is a placeholder assumption; cleaning-day error compares a payback day with the simulator's drawn cleaning day.",
    "Dispatcher comparison: one plant, one tariff, annual-average season, no price or demand forecast error; batch-slip "
    "probability, count and size are harness assumptions.",
    "Time-shifting saves rupees, not kWh: rupees, fuel GJ and electricity kWh are separate fields; no kWh or location-based CO2 "
    "saving is claimed from moving load in time.",
    "M&V: the meter is noise-free unless meter_noise_pct says otherwise, so CV(RMSE) is optimistic; the interval assumes "
    "independent constant-variance daily noise (D43); fuel only. generate_batch_plan hits the daily tonnage exactly, so kg of fabric "
    "does not vary between days and mv.py drops it as a regressor: the baseline is fitted on compiled heat alone and the "
    "production normalisation is not exercised.",
]


def fmt(v, digits: int = 1) -> str:
    return "n/a" if v is None else f"{v:,.{digits}f}"


def band(m: dict, digits: int = 1) -> str:
    return (f"{fmt(m['median'], digits)} (P10-P90 {fmt(m['p10'], digits)} to {fmt(m['p90'], digits)}; n={m['n_valid']})")


def print_summary(report: dict) -> None:
    m, p = report["metrics"], report["pooled_over_runs"]
    meta = report["metadata"]
    emit(f"UshmaShift evaluation: {meta['runs']} runs x {meta['days']} days, mode {meta['mode']}")
    emit("--- (a) dispatcher vs baselines: paired daily difference, baseline minus dispatcher; "
         "median over runs of the daily median")
    for base in BASELINES:
        emit(f"vs {COMPARE[base]}:")
        emit(f"  rupees saved per day        {band(m[f'vs_{base}.cost_saved_rs.daily_median'], 0)}")
        emit(f"  fuel saved, GJ per day      {band(m[f'vs_{base}.fuel_saved_gj.daily_median'], 2)}")
        emit(f"  heat-pump kWh added per day {band(m[f'vs_{base}.hp_elec_added_kwh.daily_median'], 0)}")
        emit(f"  peak kVA added              {band(m[f'vs_{base}.peak_kva_added.daily_median'], 0)}")
        emit(f"  days the dispatcher costs more, per run   {band(m[f'vs_{base}.days_dispatcher_costlier'], 0)}")
        emit(f"  worst single day, rupees saved            {band(m[f'vs_{base}.worst_day_cost_saved_rs'], 0)}")
        pd = report["pooled_daily"][f"vs_{base}.cost_saved_rs"]
        emit(f"  all {pd['n_days']} days pooled, rupees saved: median {fmt(pd['median'], 0)}, "
             f"P10-P90 {fmt(pd['p10'], 0)} to {fmt(pd['p90'], 0)}")
    emit("  Note: moving load in time saves rupees, not kWh. Rupees, fuel and electricity are never netted; "
         "no kWh or location-based CO2 saving is claimed.")
    emit(f"  days evaluated per run {band(m['days.evaluated'], 0)}; infeasible {band(m['days.infeasible_any_strategy'], 0)}; "
         f"fallback {band(m['days.dispatcher_fallback'], 0)}; with slip {band(m['days.with_slip'], 0)}; "
         f"demand mismatch {band(m['days.demand_mismatch_between_strategies'], 0)}")
    emit("--- (b) detectors (per-run values; pooled over all runs in brackets)")
    for kind in KINDS:
        q = p[kind]
        emit(f"{kind:<11} precision {band(m[f'detector.{kind}.precision'], 2)} [pooled {fmt(q['precision'], 2)}, "
             f"{q['true_positive_events']}/{q['events']} events]")
        emit(f"{'':<11} recall    {band(m[f'detector.{kind}.recall'], 2)} [pooled {fmt(q['recall'], 2)}, "
             f"{q['faults_hit']}/{q['faults_in_log']} faults]")
    emit(f"false alarm events per 30 days   {band(m['detector.false_alarms_per_30_days'], 2)}")
    f = p["boiler_fouling"]
    emit(f"boiler fouling: flagged before cleaning {f['flagged_before_cleaning']}/{f['faults_in_log']} faults "
         f"(pooled recall {fmt(f['recall'], 2)})")
    emit(f"  lead time, days (median per run)   {band(m['fouling.lead_time_days_median'], 1)}")
    emit(f"  cleaning-day error, days           {band(m['fouling.cleaning_day_error_days_median'], 1)}")
    emit(f"  flag days outside any fouling, per 30 days {band(m['fouling.flag_days_outside_fouling_per_30_days'], 1)}")
    emit("--- (c) M&V: synthetic baseline period, then reporting period with the dispatcher plan as metered fuel")
    emit(f"CV(RMSE) on held-out days, %      {band(m['mv.cv_rmse_pct'], 3)}")
    emit(f"fit accepted (CV <= {meta['parameters']['mv_cv_rmse_limit_pct']:g} %)     "
         f"{int(sum(v for v in m['mv.fit_accepted']['per_run'] if v is not None))}/{meta['runs']} runs")
    emit(f"estimated fuel saved, GJ          {band(m['mv.estimated_fuel_saved_gj'], 2)}")
    emit(f"true fuel saved, GJ               {band(m['mv.true_fuel_saved_gj'], 2)}")
    emit(f"error (estimate - true), GJ       {band(m['mv.error_gj'], 3)}")
    emit(f"90 % interval width, GJ          {band(m['mv.interval_width_gj'], 3)}")
    emit(f"90 % interval holds the truth in {fmt(p['mv']['interval_coverage'], 2)} of {p['mv']['runs_with_interval']} runs "
         f"(nominal 0.90)")
    emit("--- limits: see the limitations list in the JSON and the module docstring of eval/run.py")


def evaluate(args: argparse.Namespace, *, skip_git: bool = False) -> int:
    global _DEV
    _DEV = bool(args.dev)
    if args.runs < 1 or args.days < 1:
        raise HarnessError("--runs and --days must be at least 1")
    if not 0.0 <= args.slip_prob <= 1.0 or args.max_slipped_batches < 1 or args.meter_noise_pct < 0:
        raise HarnessError("invalid --slip-prob, --max-slipped-batches or --meter-noise-pct")
    out = Path(args.out) if args.out else REPORTS_DIR / ("dev_run.json" if args.dev else "final_evaluation.json")
    if not args.dev:
        problem = out_path_problem(out)
        if problem:
            raise HarnessError(problem)
    git_info = {"detectors_frozen_commit": None, "detector_files_match_tag": None, "warnings": [], "working_tree_dirty_files": None}
    if not skip_git:
        git_info = freeze_checks(args.dev)
        for w in git_info["warnings"]:
            emit(f"WARNING (dev only, a real run would refuse): {w}", err=True)
    master = config.load_dev_seed() if args.dev else read_seed_file(Path(args.seed_file) if args.seed_file else DEFAULT_SEED_FILE)
    ctx = Context(args)
    sub_seeds = derive_sub_seeds(master, args.runs)
    emit(f"{args.runs} runs x {args.days} days; {'dev seed' if args.dev else 'evaluation seed'} read, not shown")
    results = []
    started = time.time()
    for i, sub in enumerate(sub_seeds, start=1):
        t0 = time.time()
        try:
            results.append(run_one(ctx, sub))
        except Exception as e:                                    # a sub-run failure ends the evaluation; no partial table
            raise HarnessError(f"run {i}/{args.runs} failed: {type(e).__name__}: {e}") from None
        emit(f"run {i}/{args.runs} done in {time.time() - t0:.1f} s")
    agg = aggregate(results)
    report = {
        "label": DEV_TAG if args.dev else "final evaluation",
        "metadata": {
            "mode": "dev" if args.dev else "final", "runs": args.runs, "days": args.days,
            "date": datetime.date.today().isoformat(), "python": platform.python_version(),
            "git_head_commit": git_text("rev-parse", "HEAD") or None,
            "detectors_frozen_commit": git_info["detectors_frozen_commit"],
            "detector_files_match_frozen_tag": git_info["detector_files_match_tag"],
            "working_tree_dirty_files": git_info["working_tree_dirty_files"],
            "seed_in_report": False,
            "seed_derivation": "master -> random.Random(master).getrandbits(62) x K sub-seeds; see eval/run.py docstring",
            "parameters": ctx.parameters(),
        },
        **agg,
        "per_run_daily": [r["daily"] for r in results],
        "per_run_notes": [r["notes"] for r in results],
        "limitations": LIMITATIONS,
    }
    text = json.dumps(clean(report), indent=2, sort_keys=True, allow_nan=False) + "\n"
    assert_no_secret(text, "the report")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8", newline="\n")
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        print_summary(clean(report))
    assert_no_secret(buffer.getvalue(), "the summary")
    sys.stdout.write(buffer.getvalue())
    emit(f"report written: {out}")
    emit(f"total runtime {time.time() - started:.1f} s")
    return 0


# ------------------------------------------------------------------ self-check
def selfcheck() -> int:
    """Prove, on a tiny synthetic scenario with a fake seed file, that the seed value cannot reach stdout, the JSON or an
    error message; plus determinism, the output-path rule and the percentile helper. Touches only a temp folder."""
    global _DEV
    fake = "424242"
    problems: list[str] = []

    def check(ok: bool, what: str) -> None:
        print(("ok    " if ok else "FAIL  ") + what)
        if not ok:
            problems.append(what)

    ns = lambda **kw: argparse.Namespace(**{**dict(  # noqa: E731
        dev=False, seed_file=None, runs=1, days=22, out=None, slip_prob=0.5, max_slipped_batches=3,
        detector_plan="reference", meter_noise_pct=0.0, mv_fit_days=0, mv_heldout_days=6, selfcheck=False), **kw})

    with tempfile.TemporaryDirectory(prefix="ushma_selfcheck_") as tmp:
        tmpdir = Path(tmp)
        seed_file = tmpdir / "fake_seed.txt"
        seed_file.write_text(fake + "\n", encoding="utf-8")
        outputs = []
        for n in (1, 2):
            _SECRETS.clear()
            out = tmpdir / f"out{n}.json"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                code = evaluate(ns(seed_file=str(seed_file), out=str(out)), skip_git=True)
            outputs.append((buf.getvalue(), out.read_text(encoding="utf-8")))
            derived = [str(s) for s in _SECRETS if s != fake]
            check(code == 0, f"tiny run {n} finished (fake seed file, 22 days, 1 run)")
            check(fake not in outputs[-1][0], f"run {n}: fake seed value absent from stdout")
            check(fake not in outputs[-1][1], f"run {n}: fake seed value absent from the JSON")
            check(all(d not in outputs[-1][0] and d not in outputs[-1][1] for d in derived),
                  f"run {n}: sub-seeds and day seeds ({len(derived)} values) absent from stdout and JSON")
        check(outputs[0][1] == outputs[1][1], "same seed file gives a byte-identical JSON")
        report = json.loads(outputs[0][1])
        check(report["metadata"]["seed_in_report"] is False and "seed" not in {k for k in report["metadata"] if k == "seed"},
              "metadata states seed_in_report false and has no seed field")
        check(report["metrics"]["days.evaluated"]["per_run"][0] >= 1 and report["metrics"]["mv.cv_rmse_pct"]["n_valid"] == 1,
              "tiny scenario produced dispatcher days and an M&V fit")

        # an error whose own text contains the seeds must be scrubbed
        _SECRETS.clear()
        real_solve = dispatch.solve
        buf = io.StringIO()
        raw_had_seed = False
        try:
            def boom(inp, *a, **k):
                raise RuntimeError(f"solver exploded, seeds {fake} {sorted(_SECRETS, key=len)[-1]}")
            dispatch.solve = boom
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                try:
                    evaluate(ns(seed_file=str(seed_file), out=str(tmpdir / "x.json")), skip_git=True)
                    message = ""
                except HarnessError as e:
                    raw_had_seed = fake in str(e)
                    message = scrub(str(e))
                    emit(message, err=True)
        finally:
            dispatch.solve = real_solve
        check(raw_had_seed, "the injected error really carried the seed, so the scrub test is meaningful")
        check("failed" in message and fake not in message and fake not in buf.getvalue(),
              "a sub-run error that contains seed values reaches the user scrubbed")
        check(not (tmpdir / "x.json").exists(), "a failed run writes no report")

        # refusals
        _SECRETS.clear()
        try:
            read_seed_file(tmpdir / "missing.txt")
            check(False, "missing seed file is refused")
        except HarnessError as e:
            check(True, "missing seed file is refused: " + str(e)[:40] + "...")
        check(out_path_problem(REPO / "engine" / "ushma" / "x.json") is not None, "output path inside engine/ is refused")
        check(out_path_problem(REPO / "eval" / "x.json") is not None, "output path directly in eval/ is refused")
        check(out_path_problem(REPORTS_DIR / "x.json") is None, "output path in eval/reports/ is allowed")
        check(out_path_problem(tmpdir / "x.json") is None, "output path outside the repository is allowed")
        check(DEFAULT_SEED_FILE.name == "eval_seed.txt" and ".ushmashift" in str(DEFAULT_SEED_FILE),
              "default seed file name is the one named in D40 (its folder is not touched by this check)")

    check(percentile([1.0, 2.0, 3.0, 4.0, 5.0], 50) == 3.0 and abs(percentile([1.0, 2.0, 3.0, 4.0, 5.0], 10) - 1.4) < 1e-12
          and abs(percentile([1.0, 2.0, 3.0, 4.0, 5.0], 90) - 4.6) < 1e-12, "percentile helper matches numpy's default method")
    _SECRETS.clear()
    check(derive_sub_seeds(7, 5)[:3] == derive_sub_seeds(7, 3) and len(set(derive_sub_seeds(7, 20))) == 20,
          "sub-seeds: first draws do not change with K, and 20 are distinct")
    _SECRETS.clear()
    _DEV = False
    print(("SELF-CHECK FAILED: " + "; ".join(problems)) if problems else "SELF-CHECK PASSED")
    return 1 if problems else 0


# ------------------------------------------------------------------ command line
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="30-day final evaluation of UshmaShift (PROJECT 8). The seed is never printed.")
    ap.add_argument("--seed-file", help=f"file holding the evaluation seed (default {DEFAULT_SEED_FILE})")
    ap.add_argument("--dev", action="store_true", help='use dev_seed of config/eval.yaml; every line says "dev seed, not the evaluation"')
    ap.add_argument("--selfcheck", action="store_true", help="prove with a fake seed file that no seed value is written anywhere")
    ap.add_argument("--runs", type=int, default=20, help="independent sub-runs K (default 20)")
    ap.add_argument("--days", type=int, default=30, help="days per run (default 30)")
    ap.add_argument("--out", help="report path (non-dev: eval/reports/ or outside the repository)")
    ap.add_argument("--slip-prob", type=float, default=0.5, help="chance that a day has a batch slip (assumption, default 0.5)")
    ap.add_argument("--max-slipped-batches", type=int, default=3, help="a slip delays 1..N batches (assumption, default 3)")
    ap.add_argument("--detector-plan", choices=("reference", "generated"), default="reference",
                    help="batch plan repeated in the detector simulation: the reference plan (default) or one generated per run")
    ap.add_argument("--meter-noise-pct", type=float, default=0.0, help="relative sd of metered daily fuel in the M&V part (default 0)")
    ap.add_argument("--mv-fit-days", type=int, default=0, help="baseline-period days (default: config minimum)")
    ap.add_argument("--mv-heldout-days", type=int, default=6, help="held-out baseline days (default 6)")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.selfcheck:
        return selfcheck()
    try:
        return evaluate(args)
    except HarnessError as e:
        emit(f"REFUSED / FAILED: {e}", err=True)
        return 2
    except Exception as e:                                        # never show a traceback: it could carry seed values
        emit(f"unexpected {type(e).__name__}: {e}", err=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
