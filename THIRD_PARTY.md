# THIRD_PARTY.md — outside code we use

Rule (D15): a human opens each LICENSE and confirms it before the entry counts. Policy per repo: `docs/REPOS.md`.

| Name | URL | Licence (as stated by the project) | What we use | Confirmed by a human |
|---|---|---|---|---|
| PyYAML | https://github.com/yaml/pyyaml | MIT | `engine/ushma/config.py` reads `config/*.yaml` | **no — check** |
| PuLP 3.3 | https://github.com/coin-or/pulp | MIT (licence file in the installed package) | `engine/ushma/dispatch.py` builds the LP | **no — check** |
| CBC (bundled in PuLP) | https://github.com/coin-or/Cbc | EPL-1.0 (`coin-license.txt` in the package) | solves the LP; unmodified binary | **no — check** |
| pytest | https://github.com/pytest-dev/pytest | MIT | test runner, dev only | **no — check** |
| hypothesis 6.170 | https://github.com/HypothesisWorks/hypothesis | licence: unconfirmed (package metadata says MPL-2.0) | property-based tests in `engine/tests/`, dev only (D41); installs sortedcontainers 2.4.0 (metadata: Apache 2.0) | **no — check** |
| FastAPI 0.162 | https://github.com/fastapi/fastapi | MIT (package metadata) | `api/` web framework | **no — check** |
| Starlette 1.10 | https://github.com/encode/starlette | BSD-3-Clause (package metadata) | under FastAPI; CORS middleware | **no — check** |
| pydantic 2.14 | https://github.com/pydantic/pydantic | MIT (package metadata) | `api/schemas.py` | **no — check** |
| uvicorn 0.54 | https://github.com/encode/uvicorn | BSD-3-Clause (package metadata) | runs the API | **no — check** |
| httpx 0.28 | https://github.com/encode/httpx | BSD-3-Clause (package metadata) | API tests only | **no — check** |
| setuptools | https://github.com/pypa/setuptools | MIT | build backend for `engine/` | **no — check** |

**web/** (versions from `web/package.json`, licences as declared in each package):

| Name | Licence | What we use | Confirmed by a human |
|---|---|---|---|
| next 16.4.6 | MIT | app framework (16.4.3 had seven moderate advisories, D37) | **no — check** |
| react, react-dom, react-is 19.1.10 | MIT | UI library (react-is: Recharts peer) | **no — check** |
| recharts 3.10.1 | MIT | Dispatcher charts | **no — check** |
| tailwindcss, @tailwindcss/postcss 4.3.3 | MIT | styling from tokens | **no — check** |
| typescript 6.0.3 | Apache-2.0 | type checking, dev only | **no — check** |
| vitest 4.1.12, @vitejs/plugin-react 6.1.2 | MIT | unit tests, dev only | **no — check** |
| jsdom 29.1.1 | MIT | DOM for unit tests, dev only | **no — check** |
| @testing-library/react 16.3.3, @testing-library/dom 10.4.2 | MIT | component tests, dev only | **no — check** |
| @playwright/test 1.64.1 | Apache-2.0 | end-to-end tests, dev only | **no — check** |
| @axe-core/playwright 4.14.0 | MPL-2.0 | accessibility checks in tests, dev only; not shipped | **no — check** |
| Space Grotesk, IBM Plex Sans/Mono (via next/font) | SIL OFL 1.1 | self-hosted fonts | **no — check** |

| motion 14.8.0 | MIT | all animation, including the landing hero (D35) | **no — check** |

Not used: GSAP and Lenis (D35).
