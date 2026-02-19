# Supply Chain Disruption Game Copilot

Local/offline Streamlit decision-support tool for the Supply Chain Disruption Game weekly loop.

This project is designed to run beside the classroom browser game. It keeps an internal model of pipelines, inventory, backorders, disruptions, and costs, then recommends weekly order quantities.

## What This App Does

- Supports a fast weekly two-screen workflow:
  - `Order Decision`
  - `Week Results`
- Maintains a serialized session state so you can pause and resume.
- Recommends orders using implemented inventory policies.
- Tracks weekly costs and exports history to CSV.
- Tunes policy parameters with simulation.
- Recommends supplier setup combinations at game start.

## Core Concepts

- `IP` (inventory position): net on-hand + all pipeline inventory.
- `EP` (expedite position): net on-hand + local pipeline only.
- `Dual-index` policy (default):
  - local channel protects near-term service (`EP` target)
  - overseas channel fills total position gap (`IP` target)
- `Single base-stock` policy:
  - fallback for one-supplier setups.

## Project Layout

```text
sc_game_copilot/
  app.py                         # Streamlit UI
  copilot/
    config.py                    # Config dataclasses + validation
    state.py                     # Session state machine and week transitions
    cost.py                      # Weekly and setup cost math
    validation.py                # Reconciliation and mismatch checks
    simulation.py                # Monte Carlo engine
    optimize.py                  # Dual-index parameter search
    policies/
      base.py                    # Shared policy context/interfaces
      dual_index.py              # Default two-supplier policy
      single_base_stock.py       # Fallback one-supplier policy
  tests/
    ...                          # Unit and behavior tests
```

## Prerequisites

- Python 3.10+ (tested with 3.14)
- macOS/Linux/Windows terminal

## Quickstart

```bash
cd sc_game_copilot
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\\Scripts\\activate
pip install --upgrade pip
pip install -r requirements.txt
streamlit run app.py
```

Then open the local URL shown by Streamlit (typically `http://localhost:8501`).

## Running Tests

From `sc_game_copilot/`:

```bash
pytest .
```

or explicitly:

```bash
python -m pytest .
```

## Typical User Flow

1. Open `Setup / Config`.
2. Enter game parameters and supplier enablement.
3. Start a session.
4. Each week:
   - enter start-of-week values on `Order Decision`
   - mark disruption status if applicable
   - lock orders
   - enter realized demand on `Week Results`
   - advance to next week
5. Export history or save session JSON.

## Configuration and Session Files

- Config JSON stores only game parameters (`GameConfig`).
- Session JSON stores a full bundle:
  - config snapshot
  - current week index
  - pipelines
  - disruption state
  - history and cumulative cost
  - policy name and policy parameters
  - tune seed/window settings

Both are loadable from the sidebar.

## Policy Tuning and Setup Recommendation

- `Optimize parameters`:
  - runs Monte Carlo search to improve dual-index parameters.
- `Recommend supplier setup`:
  - compares feasible supplier combinations by expected simulated cost.

These setup tools use a simulation window (`H` weeks) as a long-run proxy. Live weekly recommendations themselves do not enforce a fixed game horizon cutoff.

## Documentation

- Algorithm report (LaTeX + PDF):
  - `../docs/algorithm-report/report.tex`
  - `../docs/algorithm-report/report.pdf`

## Development Notes

- Keep source imports package-based (for example `sc_game_copilot.copilot...`) in tests.
- Type hints are used throughout core modules.
- Most business logic is in pure functions under `copilot/`, which is intentional for testability.

## Troubleshooting

- `ModuleNotFoundError: No module named 'sc_game_copilot'` during tests:
  - run tests from `sc_game_copilot/`
  - ensure `tests/conftest.py` is present (it bootstraps import path)
- Streamlit session-state widget errors:
  - restart Streamlit once after major UI key changes.
