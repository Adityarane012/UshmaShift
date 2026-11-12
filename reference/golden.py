"""
UshmaShift reference calculator — the single source of truth for every number
in the pitch deck and docs. Pure Python, no dependencies.

Run:  python reference/golden.py
Tests in the real codebase must reproduce these outputs (see SPEC_MODELS.md §9).

All inputs live in REFERENCE_PLANT and TARIFF below. Labels:
  [S] sourced benchmark   [A] team assumption   [D] derived
"""
from __future__ import annotations
from dataclasses import dataclass

KJ_PER_KCAL = 4.1868
KWH_PER_GJ = 277.78
CP_WATER_MJ_PER_T_K = 4.186  # MJ per tonne water per kelvin


# ---------------------------------------------------------------- inputs
@dataclass(frozen=True)
class Plant:
    fabric_t_per_day: float = 8.0            # [A]
    operating_days: int = 330                # [A]
    fuel_mj_per_kg: float = 15.0             # [S] Vasudha 2025: 10–23 MJ/kg dyeing & finishing
    boiler_eff_base: float = 0.65            # [A] sources report 39–70% for small boilers
    dist_eff_base: float = 0.85              # [A]
    boiler_eff_fixed: float = 0.72           # [A] after Stage 1 fixes
    dist_eff_fixed: float = 0.90             # [A]
    low_temp_share: float = 0.50             # [A] share of useful heat deliverable at <=90 C (incl. preheat)
    recovery_share_of_low: float = 0.20      # [A] Stage 2 effluent recovery, share of low-temp demand
    hp_share_of_remaining_low: float = 0.70  # [A] Stage 3 heat-pump coverage
    hp_cop: float = 3.5                      # [S-based] Energy Innovation uses 3.7 for <100 C
    tank_loss_frac: float = 0.03             # [A] standing loss per day
    hp_run_hours: float = 8.0                # [D] solar window 09–17
    plant_kwh_per_kg: float = 0.15           # [S] Vasudha top of 0.04–0.15 range (real plants can be higher)
    coal_rs_per_kg: float = 9.0              # [A] sensitivity 7–12 (2022 Tiruppur audit paid 11)
    coal_gcv_kcal_per_kg: float = 4500.0     # [A]
    coal_ef_t_per_gj: float = 0.0906         # [S] CEA v22 Appendix B, Indian coal, GCV basis incl. oxidation
    grid_ef_t_per_mwh: float = 0.675         # [S] CEA v22, FY 2025-26 weighted average
    pv_rs_per_kwh: float = 4.0               # [A] effective cost of rooftop / open-access solar
    tank_delta_t_k: float = 40.0             # [A] 90 -> 50 C usable swing


@dataclass(frozen=True)
class Tariff:
    """MSEDCL HT-I industrial, simplified. VERIFY against the current MERC order."""
    energy_rs_per_kvah: float = 8.44         # [S, secondary] verify
    pf: float = 0.95                         # [A]
    mult_normal: float = 1.00                # 00:00–09:00
    mult_solar: float = 0.80                 # 09:00–17:00, annual avg of ~15%/~25% seasonal rebate (verify)
    mult_peak: float = 1.20                  # 17:00–24:00, ~+20–25% (verify)

    def rs_per_kwh(self, window: str) -> float:
        m = {"normal": self.mult_normal, "solar": self.mult_solar, "peak": self.mult_peak}[window]
        return self.energy_rs_per_kvah / self.pf * m


P, T = Plant(), Tariff()


# ---------------------------------------------------------------- core physics
def coal_rs_per_gj_fuel(p: Plant = P) -> float:
    gcv_mj_per_kg = p.coal_gcv_kcal_per_kg * KJ_PER_KCAL / 1000
    return p.coal_rs_per_kg / gcv_mj_per_kg * 1000


def coal_rs_per_gj_useful(eff: float, p: Plant = P) -> float:
    return coal_rs_per_gj_fuel(p) / eff


def hp_rs_per_gj_useful(window: str, p: Plant = P, t: Tariff = T, with_storage: bool = True) -> float:
    kwh_e = KWH_PER_GJ / p.hp_cop * (1 + p.tank_loss_frac if with_storage else 1)
    return kwh_e * t.rs_per_kwh(window)


def co2_t_per_gj_useful_coal(eff: float, p: Plant = P) -> float:
    return p.coal_ef_t_per_gj / eff


def co2_t_per_gj_useful_hp(p: Plant = P) -> float:
    return KWH_PER_GJ / p.hp_cop * p.grid_ef_t_per_mwh / 1000


# ---------------------------------------------------------------- recipe compiler (bath heat only)
def recipe_bath_heat(fabric_kg: float, liquor_ratio: float, baths: list[tuple[str, float, float]]):
    """baths: (name, T_fill_C, T_target_C). Returns dict name -> GJ/day and total."""
    water_t = fabric_kg * liquor_ratio / 1000
    out = {name: water_t * CP_WATER_MJ_PER_T_K * (t1 - t0) / 1000 for name, t0, t1 in baths}
    return out, sum(out.values())


# ---------------------------------------------------------------- pinch (problem table algorithm)
def problem_table(hot: list[tuple[float, float, float]], cold: list[tuple[float, float, float]], dtmin: float):
    """Streams as (T_supply_C, T_target_C, CP_MJ_per_K). Returns (Qh_min, Qc_min, pinch_shifted_C) in GJ."""
    shifted = [("h", ts - dtmin / 2, tt - dtmin / 2, cp) for ts, tt, cp in hot] + \
              [("c", ts + dtmin / 2, tt + dtmin / 2, cp) for ts, tt, cp in cold]
    temps = sorted({x for s in shifted for x in (s[1], s[2])}, reverse=True)
    cascade = [0.0]
    for hi, lo in zip(temps, temps[1:]):
        net = 0.0
        for kind, ts, tt, cp in shifted:
            top, bot = max(ts, tt), min(ts, tt)
            if top >= hi and bot <= lo:
                net += cp * (hi - lo) / 1000 * (1 if kind == "h" else -1)
        cascade.append(cascade[-1] + net)
    qh = -min(cascade)
    feasible = [c + qh for c in cascade]
    return qh, feasible[-1], temps[feasible.index(min(feasible))]


# ---------------------------------------------------------------- staged plant model
def staged(p: Plant = P, t: Tariff = T):
    eta0 = p.boiler_eff_base * p.dist_eff_base
    eta1 = p.boiler_eff_fixed * p.dist_eff_fixed
    F0 = p.fabric_t_per_day * p.fuel_mj_per_kg          # GJ fuel/day (t * MJ/kg = GJ)
    E = F0 * eta0                                        # useful heat GJ/day
    low = p.low_temp_share * E
    rec = p.recovery_share_of_low * low
    hp = p.hp_share_of_remaining_low * (low - rec)
    F1 = E / eta1
    F2 = (E - rec) / eta1
    F3 = (E - rec - hp) / eta1
    hp_kwh = hp / p.hp_cop * KWH_PER_GJ * (1 + p.tank_loss_frac)
    base_kwh = p.plant_kwh_per_kg * p.fabric_t_per_day * 1000
    rs_f = coal_rs_per_gj_fuel(p)
    ef, g = p.coal_ef_t_per_gj, p.grid_ef_t_per_mwh / 1000
    d = p.operating_days
    kg = p.fabric_t_per_day * 1000

    def sec(F, extra_kwh=0.0):  # final energy MJ/kg
        return (F * 1000 + (base_kwh + extra_kwh) * 3.6) / kg

    co2 = {
        "base": F0 * ef + base_kwh * g,
        "s12": F2 * ef + base_kwh * g,
        "s3_grid": F3 * ef + (base_kwh + hp_kwh) * g,
        "s3_pv": F3 * ef + base_kwh * g,
    }
    net = {w: (F2 - F3) * rs_f - hp_kwh * t.rs_per_kwh(w) for w in ("solar", "normal", "peak")}
    net["pv"] = (F2 - F3) * rs_f - hp_kwh * p.pv_rs_per_kwh
    hp_th_kwh = hp * KWH_PER_GJ
    tank_kwh = hp_th_kwh * (24 - p.hp_run_hours) / 24
    return {
        "fuel_gj": {"F0": F0, "F1": F1, "F2": F2, "F3": F3},
        "useful_gj": E, "low_gj": low, "recovered_gj": rec, "hp_heat_gj": hp,
        "coal_t_per_day": F0 / (p.coal_gcv_kcal_per_kg * KJ_PER_KCAL / 1000),
        "fuel_cost_rs_yr": F0 * rs_f * d,
        "save_rs_yr": {"s1": (F0 - F1) * rs_f * d, "s2": (F1 - F2) * rs_f * d,
                       "s12": (F0 - F2) * rs_f * d, **{f"s3_{k}": v * d for k, v in net.items()}},
        "breakeven_capex_rs_4yr": {"solar": net["solar"] * d * 4, "pv": net["pv"] * d * 4},
        "sec_mj_per_kg": {"base": sec(F0), "s12": sec(F2), "s3": sec(F3, hp_kwh)},
        "co2_t_yr": {k: v * d for k, v in co2.items()},
        "co2_kg_per_kg": {k: v / p.fabric_t_per_day for k, v in co2.items()},
        "hp_kwh_day": hp_kwh, "hp_kw_e": hp_kwh / p.hp_run_hours,
        "hp_kw_th": hp_th_kwh / p.hp_run_hours,
        "tank_m3": tank_kwh / (1.163 * p.tank_delta_t_k),
    }


# ---------------------------------------------------------------- report
if __name__ == "__main__":
    r = staged()
    eta1 = P.boiler_eff_fixed * P.dist_eff_fixed
    eta0 = P.boiler_eff_base * P.dist_eff_base
    print("== Clock flip (Rs per GJ useful heat)")
    print(f"  coal today         {coal_rs_per_gj_useful(eta0):7.0f}")
    print(f"  coal after fixes   {coal_rs_per_gj_useful(eta1):7.0f}")
    for w in ("solar", "normal", "peak"):
        print(f"  heat pump {w:<8} {hp_rs_per_gj_useful(w):7.0f}")
    print(f"== CO2 per GJ useful: coal {co2_t_per_gj_useful_coal(eta1):.3f} t | HP {co2_t_per_gj_useful_hp():.3f} t "
          f"| cut {1 - co2_t_per_gj_useful_hp() / co2_t_per_gj_useful_coal(eta1):.1%}")

    print("== Recipe compiler sanity (8 t/day, liquor ratio 1:8)")
    baths, total = recipe_bath_heat(8000, 8, [("scour/bleach", 30, 98), ("dye", 30, 60), ("soap", 30, 95), ("hot rinse", 30, 70)])
    print("  " + ", ".join(f"{k} {v:.1f}" for k, v in baths.items()), f"| total {total:.1f} GJ/day "
          f"| {total * 1000 / 8000:.2f} MJ/kg useful | {total * 1000 / 8000 / 0.5525:.1f} MJ/kg fuel @55%")

    cp = 8000 * 8 / 1000 * CP_WATER_MJ_PER_T_K  # MJ/K per bath-stage per day
    qh, qc, pinch = problem_table(
        hot=[(95, 40, cp), (60, 40, cp), (90, 40, cp), (65, 40, cp)],
        cold=[(30, 98, cp), (30, 60, cp), (30, 95, cp), (30, 70, cp)], dtmin=10)
    print(f"== Pinch (time-average): Qh_min {qh:.1f} GJ, Qc_min {qc:.1f} GJ, shifted pinch {pinch:.0f} C, "
          f"max recovery {total - qh:.1f} GJ/day ({(total - qh) / total:.0%})")

    print("== Staged results")
    for k, v in r.items():
        print(f"  {k}: {v}")
