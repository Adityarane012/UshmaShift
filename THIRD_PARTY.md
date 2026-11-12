# THIRD_PARTY.md — outside code we use

Rule (D15): a human opens each LICENSE and confirms it before the entry counts. Policy per repo: `docs/REPOS.md`.

| Name | URL | Licence (as stated by the project) | What we use | Confirmed by a human |
|---|---|---|---|---|
| PyYAML | https://github.com/yaml/pyyaml | MIT | `engine/ushma/config.py` reads `config/*.yaml` | **no — check** |
| PuLP 3.3 | https://github.com/coin-or/pulp | MIT (licence file in the installed package) | `engine/ushma/dispatch.py` builds the LP | **no — check** |
| CBC (bundled in PuLP) | https://github.com/coin-or/Cbc | EPL-1.0 (`coin-license.txt` in the package) | solves the LP; unmodified binary | **no — check** |
| pytest | https://github.com/pytest-dev/pytest | MIT | test runner, dev only | **no — check** |
| setuptools | https://github.com/pypa/setuptools | MIT | build backend for `engine/` | **no — check** |

Not yet installed, planned: FastAPI, Next.js, Recharts, Motion. Add a row when each lands.
