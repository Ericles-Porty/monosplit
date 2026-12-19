"""Precision of the results of the paper: confidence intervals of Cliff's delta and what the design can detect.

Complements scripts/gerar_dados.py. It reads the metric rows of the dump, so it needs neither
MongoDB nor a model. From the root of this package:

    uv run python scripts/intervalos_delta.py                    # writes work/paper-data/en/
    uv run python scripts/intervalos_delta.py --saida <folder>   # another output folder

For the main run (experiment `final`) and the second run (`full`), with the four applications
pooled (40 pairs) and for each application alone (10 pairs), it computes Cliff's delta of the LLM
against each control and the 95% interval of Feng and Cliff (2004); see
monosplit.analysis.cliffs_delta_interval. It also gives the smallest standardised mean difference
that the paired t test detects with 80% power, at alpha = 0.05 and at 0.05 / 8, the strictest level
of the Holm procedure over the eight comparisons of a variant.

Files written:

    numeros_ic.tex         \\dado{key}: the numbers quoted in the text
    intervalos_delta.json  every delta and interval, with full precision
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from monosplit.analysis import ALPHA, cliffs_delta, cliffs_delta_interval, detectable_effect

ROOT = Path(__file__).resolve().parent.parent
APPS = ("jpetstore", "acmeair", "daytrader", "plants")
VARIANTS = ("original", "obfuscated")
CONTROLS = {"ah": "ah:neighbors:complete", "random": "random"}
METRICS = ("sm", "ifn", "icp", "ned")
RUNS = {"final": "", "full": "rep-"}  # experiment -> prefix of its keys


def f2(x: float) -> str:
    """Two decimals with the LaTeX minus sign and no sign on a rounded zero, as in gerar_dados.py."""
    text = f"{x:.2f}"
    return (text[1:] if float(text) == 0 and text.startswith("-") else text).replace("-", "\\textminus ")


def intervals(rows: list[dict], experiment: str, profile: str) -> list[dict]:
    values: dict[tuple, dict[int, dict]] = {}
    for r in rows:
        if r["experiment"] == experiment and r["profile"] == profile:
            values.setdefault((r["app"], r["variant"], r["method"]), {})[r["run"]] = r
    out = []
    for scope, apps in (("all", APPS), *((app, (app,)) for app in APPS)):
        for variant in VARIANTS:
            for control, method in CONTROLS.items():
                for metric in METRICS:
                    llm, other = [], []
                    for app in apps:
                        a, b = values[(app, variant, "llm")], values[(app, variant, method)]
                        if a.keys() != b.keys():
                            raise SystemExit(f"{experiment}/{app}/{variant}: runs without a {method} pair")
                        llm += [a[run][metric] for run in sorted(a)]
                        other += [b[run][metric] for run in sorted(a)]
                    low, high = cliffs_delta_interval(llm, other)
                    out.append({"experiment": experiment, "scope": scope, "variant": variant, "control": control,
                                "metric": metric, "pairs": len(llm), "delta": cliffs_delta(llm, other),
                                "low": low, "high": high})
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dump", default=str(ROOT / "dump" / "monosplit"), help="folder of the database dump")
    parser.add_argument("--profile", default="gpt-6.1-sol-high", help="LLM profile (default: gpt-6.1-sol-high)")
    parser.add_argument("--saida", default=str(ROOT / "work" / "paper-data" / "en"), help="output folder")
    args = parser.parse_args()
    out = Path(args.saida).resolve()
    out.mkdir(parents=True, exist_ok=True)

    lines = (Path(args.dump) / "metrics.jsonl").read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines if line.strip()]
    results = {experiment: intervals(rows, experiment, args.profile) for experiment in RUNS}
    numbers: dict[str, str] = {}
    for experiment, prefix in RUNS.items():
        for r in results[experiment]:
            key = f"{prefix}ic-{r['scope']}-{r['variant']}-{r['control']}-{r['metric']}"
            numbers[f"{key}-low"], numbers[f"{key}-high"] = f2(r["low"]), f2(r["high"])

    # Agreement of the runs: pooled deltas of the second run inside the interval of the main run.
    pooled = [(a, b) for a, b in zip(results["final"], results["full"]) if a["scope"] == "all"]
    numbers["ic-rep-inside"] = str(sum(a["low"] <= b["delta"] <= a["high"] for a, b in pooled))
    numbers["ic-rep-total"] = str(len(pooled))

    comparisons = len(CONTROLS) * len(METRICS)
    detectable = {}
    for scope, pairs in (("all", 40), ("app", 10)):
        for level, alpha in (("alpha", ALPHA), ("holm", ALPHA / comparisons)):
            detectable[f"{scope}-{level}"] = detectable_effect(pairs, alpha)
            numbers[f"mde-{scope}-{level}"] = f2(detectable[f"{scope}-{level}"])

    tex = ["% Gerado por intervalos_delta.py. Nao edite: rode o script de novo.",
           "\\providecommand{\\dado}[1]{\\csname dado@#1\\endcsname}"]
    tex += [f"\\expandafter\\def\\csname dado@{k}\\endcsname{{{v}}}" for k, v in sorted(numbers.items())]
    (out / "numeros_ic.tex").write_text("\n".join(tex) + "\n", encoding="utf-8")
    payload = {"intervals": [r for rs in results.values() for r in rs], "detectable_effect": detectable}
    (out / "intervalos_delta.json").write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")
    print(f"data written to {out}")


if __name__ == "__main__":
    main()
