# engine/CLAUDE.md — rules for the `ushma` library

Root `CLAUDE.md` invariants apply. In addition, inside `engine/`:

- **Pure functions.** No file, network or clock access outside `config.py` (reads YAML) and `scenarios.py`
  (writes JSON). No global state. Randomness only via an explicit `seed` argument.
- **Units in every name:** `_gj`, `_kwh_th`, `_kw_e`, `_rs_per_kwh`, `_c`, `_k`, `_m3`, `_t_per_gj`.
  Thermal and electric power are different quantities.
- **Inputs are frozen dataclasses from `types.py`.** Do not add a new shape elsewhere.
- **Docstring = equation + units + SPEC section.** If the formula is not in `docs/SPEC_MODELS.md`, stop and ask.
- **No constants in code** for prices, efficiencies, emission factors or tariffs — read from config.
- **No energy-system or pinch frameworks** imported under `ushma/`. `tests/oracle/` may use them.
- **Before finishing:** `pytest engine/tests -q` green, including `test_golden.py`. Never change a golden
  value or `reference/golden.py` to make a test pass — a mismatch means the new code is wrong, or the spec
  must change by a human decision recorded in `DECISIONS.md`.
- `dispatch.py`: PuLP + CBC, 20 s limit, return best found; on infeasibility return the violated
  constraint family in plain words instead of raising.
