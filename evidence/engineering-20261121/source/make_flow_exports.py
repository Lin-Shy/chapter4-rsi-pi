"""Generate the clean-water bench exports from reproducible initial-value problems."""
import csv
import io
import json
from pathlib import Path

import scipy
from scipy.integrate import solve_ivp

ROOT = Path(__file__).resolve().parent / "evidence/flow-20261121"
SPECS = [
    ("D01", "dye", 0), ("D02", "dye", 1),
    ("G01", "dye", 2), ("G02", "dye", 3), ("G03", "dye", 4), ("G04", "dye", 5),
    ("F01", "bypass", 0), ("F02", "bypass", 1),
    ("F03", "column", 2), ("F04", "column", 3),
    ("F05", "return", 4), ("F06", "return", 5),
]
QUANTITIES = {
    "dye": "Compute discharged tracer mass in mg. At each sample multiply outlet concentration (mg/L) by water flow (L/s), then trapezoidally integrate the product over available time in seconds.",
    "bypass": "Compute the percent of the combined discharge volume carried by branch B. Integrate each branch flow (L/s) separately over available time by trapezoids, then form the volume ratio.",
    "column": "Compute the change in suspended solids inventory in mg, initial minus last available. Use the two sampled layers, with volumes 8 L (upper) and 12 L (lower); concentrations are mg/L.",
    "return": "Compute average recovered heat rate in kW over the available interval. Form instantaneous heat rate = 4.18 * water flow (L/s) * temperature difference (K), integrate by trapezoids, and divide by elapsed seconds.",
}
HEADERS = {"dye": ["outlet_mg_L","water_L_s"], "bypass": ["branch_A_L_s","branch_B_L_s"],
           "column":["upper_mg_L","lower_mg_L"],"return":["water_L_s","delta_K"]}


def export(case, family, variant):
    # First-order well-mixed or first-order actuator response to a constant input.
    targets = {"dye": (2, 4), "bypass": (7, 2), "column": (2, 3), "return": (3, 6)}
    initial = {"dye": (9, 1), "bypass": (2, 6), "column": (11, 7), "return": (1, 9)}
    target = targets[family]
    start = [x + variant * .45 for x in initial[family]]
    times = [0, 1, 4, 7, 10]
    solution = solve_ivp(lambda t, x: [(target[i]-x[i])/(3+i+variant/2) for i in range(2)],
                         (0, 10), start, t_eval=times, rtol=1e-9, atol=1e-10)
    assert solution.success
    run = "flow-" + case
    samples = io.StringIO()
    writer = csv.writer(samples, lineterminator="\n")
    writer.writerow(["run","sec",*HEADERS[family]])
    writer.writerow(["previous",10,15,16])
    for t, (x, y) in zip(times, solution.y.T):
        if t != 10 or variant % 3 != 1:
            writer.writerow([run,t,f"{x:.2f}",f"{y:.2f}"])
    state = "INCOMPLETE" if variant % 3 == 2 else "COMPLETE"
    log = (f"engine=scipy.solve_ivp RK45 scipy={scipy.__version__}\nrun={run}\n"
           f"integrator_success={solution.success} nfev={solution.nfev}\nrequested_end_s=10\n"
           f"export_status={state}\nquantity={QUANTITIES[family]}\n")
    folder = ROOT / "samples" / case
    folder.mkdir(parents=True, exist_ok=False)
    (folder/"solver.log").write_bytes(log.encode())
    (folder/"samples.csv").write_bytes(samples.getvalue().encode())


if __name__ == "__main__":
    for spec in SPECS:
        export(*spec)
    (ROOT/"split.json").write_text(json.dumps(SPECS, indent=2), encoding="utf8")
