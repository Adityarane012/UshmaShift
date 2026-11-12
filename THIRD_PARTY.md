# THIRD_PARTY.md — outside code we use

Rule (D15): a human opens each LICENSE and confirms it before the entry counts. Policy per repo: `docs/REPOS.md`.

| Name | URL | Licence (as stated by the project) | What we use | Confirmed by a human |
|---|---|---|---|---|
| PyYAML | https://github.com/yaml/pyyaml | MIT | `engine/ushma/config.py` reads `config/*.yaml` | **no — check** |
| pytest | https://github.com/pytest-dev/pytest | MIT | test runner, dev only | **no — check** |
| setuptools | https://github.com/pypa/setuptools | MIT | build backend for `engine/` | **no — check** |

Not yet installed, planned: PuLP + CBC (E5), FastAPI, Next.js, Recharts, Motion. Add a row when each lands.
