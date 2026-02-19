# Weekly Order Algorithm Report (LaTeX)

This directory contains a standalone PDF report describing how weekly order recommendations are derived in the Supply Chain Disruption Game Copilot.

## Build

```bash
cd docs/algorithm-report
latexmk -pdf -interaction=nonstopmode -halt-on-error main.tex
```

Primary build output:

- `docs/algorithm-report/main.pdf`

Create the requested deliverable name:

```bash
cd docs/algorithm-report
cp main.pdf report.pdf
```

Final deliverable:

- `docs/algorithm-report/report.pdf`

## Structure

- `main.tex`
- `sections/01_formula_card.tex`
- `sections/02_runbook.tex`
- `sections/03_math_derivations.tex`
- `sections/04_code_traceability.tex`
- `sections/appendix_worked_example.tex`
- `sections/appendix_optimizer_and_supplier_setup.tex`
- `assets/`
