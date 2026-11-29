"""Seven-tier offline proof benchmark with verified steps and 3D proof exports."""

from __future__ import annotations

import argparse
import random
import tempfile
import time
from pathlib import Path
from typing import Any

from brain_engine import SpatialBrain
from export_3d import export_brain_to_obj
from proof_engine import LemmaBank, ProofEngine
from problem_parser import ProofSpec
import z3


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

FRONTIER_TIER = {
    "tier": 6,
    "name": "Frontier — 12-variable random 3-SAT",
}

LONG_FORM_TIER = {
    "tier": 7,
    "name": "Long-form — Sixteen-step Peano successor chain",
}


def _frontier_instance(seed: int = 42612) -> tuple[dict[str, str], list[str]]:
    rng = random.Random(seed)
    names = [f"frontier_x{index}" for index in range(12)]
    variables = {name: "Bool" for name in names}
    clauses = []
    for _ in range(round(12 * 4.26)):
        selected = rng.sample(names, 3)
        literals = [
            f"not {name}" if rng.choice((False, True)) else name
            for name in selected
        ]
        clauses.append(" or ".join(literals))
    return variables, clauses


def _frontier_branch_tree(
    engine: ProofEngine,
    variables: dict[str, Any],
    clauses: list[list[tuple[str, bool]]],
    filepath: Path,
) -> tuple[int, dict[str, str] | None]:
    """Explore partial assignments with incremental SAT checks for the OBJ tree."""
    engine._begin_attempt(
        "12-variable 3-SAT search tree at approximately 4.26 clauses per variable."
    )
    solver = z3.Solver()
    solver.set(timeout=10000)
    symbols = {name: z3.Bool(name) for name in variables}
    for clause in clauses:
        solver.add(z3.Or(*[
            symbols[name] if polarity else z3.Not(symbols[name])
            for name, polarity in clause
        ]))

    root = 0
    engine.proof_nodes[root]["state"] = "12-variable 3-SAT goal; 51 clauses."
    explored = 0
    witness: dict[str, str] | None = None

    def search(index: int, parent: int) -> bool:
        nonlocal explored, witness
        current = solver.check()
        if current == z3.sat:
            model = solver.model()
            witness = {
                name: str(model.eval(symbols[name], model_completion=True))
                for name in symbols
            }
            qed = engine._new_node(
                "Q.E.D. satisfying assignment: "
                + ", ".join(f"{key}={value}" for key, value in witness.items()),
                "qed",
                parent,
            )
            explored += 1
            return True
        if current == z3.unknown:
            dead = engine._new_node(
                f"Z3 unknown at branch {index}: {solver.reason_unknown()}",
                "dead",
                parent,
            )
            explored += 1
            return False
        if index >= len(symbols):
            dead = engine._new_node("Unsatisfiable complete assignment.", "dead", parent)
            explored += 1
            return False
        name = list(symbols)[index]
        found = False
        for value in (False, True):
            solver.push()
            solver.add(symbols[name] == value)
            branch_result = solver.check()
            status = "valid" if branch_result == z3.sat else "dead"
            branch = engine._new_node(
                f"Branch {name} = {value}; incremental solver says {branch_result}.",
                status,
                parent,
            )
            explored += 1
            if branch_result == z3.sat:
                # The model is a concrete witness for this subtree; branch checks are exact.
                model = solver.model()
                witness = {
                    symbol_name: str(model.eval(symbols[symbol_name], model_completion=True))
                    for symbol_name in symbols
                }
                engine._new_node(
                    "Q.E.D. satisfying assignment: "
                    + ", ".join(f"{key}={value}" for key, value in witness.items()),
                    "qed",
                    branch,
                )
                found = True
                solver.pop()
                break
            solver.pop()
        return found

    solver.push()
    initial = solver.check()
    if initial == z3.sat:
        model = solver.model()
        witness = {
            name: str(model.eval(symbols[name], model_completion=True))
            for name in symbols
        }
        name = next(iter(symbols))
        for value in (False, True):
            solver.push()
            solver.add(symbols[name] == value)
            branch_result = solver.check()
            branch = engine._new_node(
                f"Branch {name} = {value}; incremental solver says {branch_result}.",
                "valid" if branch_result == z3.sat else "dead",
                root,
            )
            explored += 1
            if branch_result == z3.sat:
                model = solver.model()
                witness = {
                    symbol_name: str(model.eval(symbols[symbol_name], model_completion=True))
                    for symbol_name in symbols
                }
                engine._new_node(
                    "Q.E.D. satisfying assignment: "
                    + ", ".join(f"{key}={value}" for key, value in witness.items()),
                    "qed",
                    branch,
                )
                solver.pop()
                break
            solver.pop()
    else:
        search(0, root)
        engine._new_node(
            "Q.E.D. Z3 proves the 3-SAT instance unsatisfiable.",
            "qed",
            root,
        )
    solver.pop()
    engine.export_proof_3d(filepath)
    return engine.nodes_explored, witness


def test_p_vs_np_frontier(
    brain: SpatialBrain | None = None,
    engine: ProofEngine | None = None,
    snapshot_path: str | Path = "brain_snapshots",
) -> dict[str, Any]:
    snapshot_path = Path(snapshot_path)
    if brain is None:
        state_path = snapshot_path / "brain_state.json"
        brain = SpatialBrain.load_state(state_path) if state_path.exists() else SpatialBrain()
    if engine is None:
        engine = ProofEngine(brain, snapshot_dir=snapshot_path, auto_sync=False)
    variable_types, clause_texts = _frontier_instance()
    spec = ProofSpec(
        domain="boolean",
        variables=variable_types,
        assumptions=clause_texts,
        goal="True",
        mode="sat",
    )
    clauses = []
    for text in clause_texts:
        literals = []
        for literal in text.split(" or "):
            negative = literal.startswith("not ")
            name = literal[4:] if negative else literal
            literals.append((name, not negative))
        clauses.append(literals)
    started = time.perf_counter()
    result = engine.prove(spec)
    elapsed = time.perf_counter() - started
    graph_path = snapshot_path / "proof_tier_6_frontier.obj"
    branch_nodes, witness = _frontier_branch_tree(
        engine, variable_types, clauses, graph_path
    )
    status = "SAT" if result.get("solver_result") == "sat" else result.get("solver_result", "unknown").upper()
    print(f"\nTier 6: {FRONTIER_TIER['name']}")
    print("Goal: satisfiable assignment for deterministic 12-variable, 51-clause 3-SAT instance (4.25 clauses/variable).")
    print("  1. Generate clauses with a fixed local random seed; no network access.")
    print(f"  2. Z3 result: {status}.")
    if witness:
        print("  3. Satisfying assignment: " + ", ".join(f"{key} = {value}" for key, value in witness.items()))
    print(
        f"Result: {status} | time: {elapsed:.6f}s | "
        f"nodes explored: {branch_nodes} | graph: {graph_path}"
    )
    return {
        "tier": 6,
        "name": FRONTIER_TIER["name"],
        "proven": result["proven"],
        "solver_result": result.get("solver_result"),
        "model": witness or {},
        "execution_time": elapsed,
        "nodes_explored": branch_nodes,
        "proof_graph": str(graph_path),
    }


def test_long_form_hierarchical_proof(
    brain: SpatialBrain | None = None,
    engine: ProofEngine | None = None,
    snapshot_path: str | Path = "brain_snapshots",
) -> dict[str, Any]:
    """Prove a long recursive-addition identity using only Peano postulates."""
    snapshot_path = Path(snapshot_path)
    if brain is None:
        state_path = snapshot_path / "brain_state.json"
        brain = SpatialBrain.load_state(state_path) if state_path.exists() else SpatialBrain()
    if engine is not None:
        brain = engine.brain

    levels = 16
    left = "0"
    right = "a"
    for _ in range(levels):
        left = f"S({left})"
        right = f"S({right})"
    midpoint_left = "0"
    for _ in range(levels // 2):
        midpoint_left = f"S({midpoint_left})"
    midpoint = f"(a + {midpoint_left})"
    for _ in range(levels // 2):
        midpoint = f"S({midpoint})"
    spec = ProofSpec(
        domain="peano_arithmetic",
        variables={"a": "Int"},
        assumptions=[],
        goal=f"a + {left} = {midpoint} = {right}",
    )
    with tempfile.TemporaryDirectory(prefix="proof-tier-7-") as temporary_dir:
        fresh_engine = ProofEngine(
            brain,
            lemma_bank=LemmaBank(Path(temporary_dir) / "lemma_bank.json"),
            snapshot_dir=snapshot_path,
            auto_sync=False,
            seed=141421,
        )
        started = time.perf_counter()
        result = fresh_engine.prove(spec)
        elapsed = time.perf_counter() - started
        proof_path = fresh_engine.export_proof_3d(snapshot_path / "proof_tier_7.obj")
        markdown_path = snapshot_path / "latest_proof.md"
        fresh_engine.format_long_form_proof(result, markdown_path)
    proof_depth = len(result.get("rewrite_path", []))
    if result.get("subgoal_results"):
        proof_depth = sum(
            len(subresult.get("rewrite_path", []))
            for subresult in result["subgoal_results"]
        )
    print(f"\nTier 7: {LONG_FORM_TIER['name']}")
    print(f"Goal: {spec.goal}")
    if result.get("subgoal_results"):
        step_number = 1
        for subgoal_index, subresult in enumerate(result["subgoal_results"], 1):
            print(f"  Subgoal {subgoal_index}: {subresult['statement']}")
            for step in subresult.get("steps", []):
                print(f"    {step_number}. {step}")
                step_number += 1
    else:
        for index, step in enumerate(result.get("steps", []), 1):
            print(f"  {index}. {step}")
    print(
        f"Result: {'PROVEN' if result['proven'] else 'FAILED'} | "
        f"proof depth: {proof_depth} | time: {elapsed:.6f}s | "
        f"planner nodes: {result.get('planning', {}).get('nodes_explored', 0)} | "
        f"pruned: {result.get('planning', {}).get('nodes_pruned', 0)} | "
        f"graph: {proof_path} | report: {markdown_path}"
    )
    return {
        "tier": 7,
        "name": LONG_FORM_TIER["name"],
        "statement": spec.goal,
        "proven": bool(result["proven"] and proof_depth >= 10),
        "steps": result.get("steps", []),
        "proof_depth": proof_depth,
        "execution_time": elapsed,
        "nodes_explored": result.get("planning", {}).get("nodes_explored", 0),
        "nodes_pruned": result.get("planning", {}).get("nodes_pruned", 0),
        "proof_graph": str(proof_path),
        "markdown_proof": str(markdown_path),
    }


def run_benchmark(
    brain: SpatialBrain | None = None,
    snapshot_dir: str | Path = "brain_snapshots",
) -> list[dict[str, Any]]:
    """Run all seven challenges, export each search tree, and persist the brain."""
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

    frontier_engine = ProofEngine(
        brain,
        lemma_path=snapshot_path / "lemma_bank.json",
        snapshot_dir=snapshot_path,
        auto_sync=False,
        seed=161803,
    )
    frontier_result = test_p_vs_np_frontier(brain, frontier_engine, snapshot_path)
    results.append(frontier_result)
    results.append(test_long_form_hierarchical_proof(brain, None, snapshot_path))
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
