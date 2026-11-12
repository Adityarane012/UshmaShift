# REPOS.md — outside code we lean on, and how

Three modes. Never blur them:
- **DEP** — install and call it.
- **ORACLE** — do not ship it; use it in tests to cross-check our own implementation.
- **READ** — read the code/docs for modelling ideas; write our own.

Rule before any DEP or copied snippet: open the repo's LICENSE yourself, confirm it permits use, and add a
line to `THIRD_PARTY.md` (name, URL, licence, what we use). Licences below are *not* verified here.
Also re-check the hackathon T&C on third-party code and declare everything in the submission.

## Engine
| Repo | Mode | Use for | Note |
|---|---|---|---|
| `coin-or/pulp` | DEP | E5 dispatcher MILP (ships with the CBC solver, no Windows install pain) | Already in CLAUDE.md |
| `ERGO-Code/HiGHS` (`highspy`) | DEP (fallback) | Faster solver if CBC exceeds the 20 s limit | Swap via PuLP's HiGHS interface |
| OpenPinch (PyPI `OpenPinch`) | ORACLE | Cross-check E3: our problem table vs theirs on the golden case and one textbook case | Pinch + total-site toolkit; heavier than we need to ship |
| `anicusan/PyPinch` · `FitzOReilly/pina` | READ | Small readable problem-table / composite-curve implementations | Good to read *after* attempting E3 yourself |
| `oemof/oemof-solph` | READ | How a mature tool formulates storage balance, cyclic SoC, min-load binaries | Do not adopt the framework — it hides the MILP we are being judged on |
| `oemof/oemof-thermal` | READ | Stratified thermal storage loss model (U-value, surface) to replace our flat 3 %/day | Has a validation write-up we can cite |
| `FZJ-IEK3-VSA/hplib` | READ | Heat-pump COP-vs-temperature fits from manufacturer data | Residential units — sanity range only, not our ≤90 °C industrial case |
| `oemof/tespy` | READ (stretch) | Cycle-level heat-pump model if a judge asks "where does COP 3.5 come from" | Not needed for P0 |
| eemeter / OpenDSM (CalTRACK methods) | READ | M&V conventions: baseline fit, CV(RMSE), reporting | Built for building meters; our regression is 20 lines — don't import |
| `simpy` | DEP (optional) | Batch/queue events in SIM if hand-rolled loops get messy | Decide after SIM v1, not before |

## Web
| Repo | Mode | Use for |
|---|---|---|
| `motiondivision/motion` | DEP | All in-app motion; hero if GSAP is dropped |
| `greensock/GSAP` (+ ScrollTrigger) | DEP | The one pinned scroll-scrubbed hero only |
| `darkroomengineering/lenis` | DEP | Smooth scroll on the landing page only |
| `shadcn-ui/ui` | DEP (copy-in) | Buttons, tabs, dialog, slider — restyled with our tokens |
| `recharts/recharts` | DEP | App charts |
| `fastapi/full-stack-fastapi-template` | READ | Project layout, settings, test structure — do not clone (auth/DB we don't need) |

## Off-limits
- Other Yuva Yodha teams' public repos: awareness only. Copy nothing — not code, not copy, not numbers.
- UI template kits (Aceternity, Magic UI): single techniques at most, never whole sections.

## Why "ORACLE" instead of "DEP" for pinch
The jury scores *our* Auto-Pinch. Importing a library makes E3 a wrapper and removes the thing we claim.
Writing ~80 lines ourselves and proving they agree with an independent implementation is both more
defensible and a stronger test than golden values alone (two independent implementations rarely share a bug).
