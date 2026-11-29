"""Five-tier offline proof benchmark with verified steps and 3D proof exports."""

from __future__ import annotations

import argparse
import time
from pathlib import Path
from typing import Any

from brain_engine import SpatialBrain
from export_3d import export_brain_to_obj
from proof_engine import ProofEngine


TIERS: list[dict[str, Any]] = [
    {
        "tier": 1,
        "name": "Beginner — Odd-Square Parity",
        "statement": "(2*k + 1)**2 is always odd",
        "spec": {
            "kind": "odd_square",
            "statement": "(2*k + 1)**2 is always odd",
            "variable": "k",
        },
    },
    {
        "tier": 2,
        "name": "Intermediate — Gauss Summation Induction",
        "statement": "Sum(i, (i, 1, n)) == n*(n+1)/2",
        "spec": {
            "kind": "induction_sum",
            "statement": "Sum(i, (i, 1, n)) == n*(n+1)/2",
            "variable": "n",
        },
    },
    {
        "tier": 3,
        "name": "Advanced — Two-Variable AM-GM",
        "statement": "(a + b)/2 >= sqrt(a*b), for a,b >= 0",
        "spec": {
            "kind": "am_gm",
            "statement": "(a + b)/2 >= sqrt(a*b), for a,b >= 0",
        },
    },
    {
        "tier": 4,
        "name": "Mastery — Irrationality of sqrt(2)",
        "statement": "No coprime positive integers p,q satisfy p**2 == 2*q**2",
        "spec": {
            "kind": "irrational_sqrt2",
            "statement": "No coprime positive integers p,q satisfy p**2 == 2*q**2",
        },
    },
    {
        "tier": 5,
        "name": "Hardest — Nesbitt's Three-Variable Cyclic Inequality",
        "statement": "a/(b+c) + b/(a+c) + c/(a+b) >= 3/2, for a,b,c > 0",
        "spec": {
            "kind": "nesbitt",
            "statement": "a/(b+c) + b/(a+c) + c/(a+b) >= 3/2, for a,b,c > 0",
        },
    },
]


def run_benchmark(
    brain: SpatialBrain | None = None,
    snapshot_dir: str | Path = "brain_snapshots",
) -> list[dict[str, Any]]:
    """Run all five challenges, export each search tree, and persist the brain."""
    snapshot_path = Path(snapshot_dir)
    snapshot_path.mkdir(parents=True, exist_ok=True)
    brain = brain or (
        SpatialBrain.load_state(snapshot_path / "brain_state.json")
        if (snapshot_path / "brain_state.json").exists()
        else SpatialBrain()
    )
    engine = ProofEngine(
        brain,
        lemma_path=snapshot_path / "lemma_bank.json",
        snapshot_dir=snapshot_path,
        auto_sync=False,
        seed=271828,
    )
    results = []
    for tier in TIERS:
        started = time.perf_counter()
        result = engine.prove(tier["spec"])
        elapsed = time.perf_counter() - started
        proof_path = engine.export_proof_3d(
            snapshot_path / f"proof_tier_{tier['tier']}.obj"
        )
        report = {
            "tier": tier["tier"],
            "name": tier["name"],
            "statement": tier["statement"],
            "proven": result["proven"],
            "steps": result["steps"],
            "execution_time": elapsed,
            "nodes_explored": result["nodes_explored"],
            "proof_graph": str(proof_path),
            "theorem_id": result["theorem_id"],
        }
        results.append(report)
        print(f"\nTier {tier['tier']}: {tier['name']}")
        print(f"Goal: {tier['statement']}")
        for step_number, step in enumerate(result["steps"], 1):
            print(f"  {step_number}. {step}")
        print(
            f"Result: {'PROVEN' if result['proven'] else 'FAILED'} | "
            f"time: {elapsed:.6f}s | nodes explored: {result['nodes_explored']} | "
            f"graph: {proof_path}"
        )

    brain.save_state(snapshot_path / "brain_state.json")
    export_brain_to_obj(brain, snapshot_path / "brain_state.obj")
    failures = [result["tier"] for result in results if not result["proven"]]
    print(f"\nBenchmark: {len(results) - len(failures)}/{len(results)} proofs succeeded.")
    if failures:
        print(f"Failed tiers: {', '.join(map(str, failures))}")
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshots", default="brain_snapshots")
    args = parser.parse_args()
    results = run_benchmark(snapshot_dir=args.snapshots)
    return 0 if all(result["proven"] for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
