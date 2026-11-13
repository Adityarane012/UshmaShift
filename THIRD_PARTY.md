# THIRD_PARTY.md — outside code we use

Rule (D15): a human opens each LICENSE and confirms it before the entry counts. Policy per repo: `docs/REPOS.md`.

| Name | URL | Licence (as stated by the project) | What we use | Confirmed by a human |
|---|---|---|---|---|
| PyYAML | https://github.com/yaml/pyyaml | MIT | `engine/ushma/config.py` reads `config/*.yaml` | **no — check** |
| PuLP 3.3 | https://github.com/coin-or/pulp | MIT (licence file in the installed package) | `engine/ushma/dispatch.py` builds the LP | **no — check** |
| CBC (bundled in PuLP) | https://github.com/coin-or/Cbc | EPL-1.0 (`coin-license.txt` in the package) | solves the LP; unmodified binary | **no — check** |
| pytest | https://github.com/pytest-dev/pytest | MIT | test runner, dev only | **no — check** |
| FastAPI 0.162 | https://github.com/fastapi/fastapi | MIT (package metadata) | `api/` web framework | **no — check** |
| Starlette 1.10 | https://github.com/encode/starlette | BSD-3-Clause (package metadata) | under FastAPI; CORS middleware | **no — check** |
| pydantic 2.14 | https://github.com/pydantic/pydantic | MIT (package metadata) | `api/schemas.py` | **no — check** |
| uvicorn 0.54 | https://github.com/encode/uvicorn | BSD-3-Clause (package metadata) | runs the API | **no — check** |
| httpx 0.28 | https://github.com/encode/httpx | BSD-3-Clause (package metadata) | API tests only | **no — check** |
| setuptools | https://github.com/pypa/setuptools | MIT | build backend for `engine/` | **no — check** |

Not yet installed, planned: Next.js, Recharts, Motion. Add a row when each lands.
