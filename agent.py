"""Unified offline CLI for local knowledge, STEM reasoning, and discovery."""

from __future__ import annotations

import argparse
from pathlib import Path

from brain_engine import SpatialBrain
from export_3d import export_brain_to_obj
from knowledge_reader import ingest_books
from math_inventor import MathInventor
from proof_engine import ProofEngine
from stem_reasoner import STEMReasoner
from benchmark import run_benchmark


SNAPSHOT_DIR = Path("brain_snapshots")
STATE_PATH = SNAPSHOT_DIR / "brain_state.json"
OBJ_PATH = SNAPSHOT_DIR / "brain_state.obj"
THEOREM_PATH = SNAPSHOT_DIR / "discovered_theorems.md"


def _load_brain() -> SpatialBrain:
    return SpatialBrain.load_state(STATE_PATH) if STATE_PATH.exists() else SpatialBrain()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    ingest = commands.add_parser("ingest", help="ingest new local books and notes")
    ingest.add_argument("--books", default="books", help="local books directory")
    ask = commands.add_parser("ask", help="solve a STEM or math question")
    ask.add_argument("question", nargs="+")
    curious = commands.add_parser("curious", help="show current knowledge-gap questions")
    curious.add_argument("--top-k", type=int, default=3)
    invent = commands.add_parser("invent", help="run autonomous theorem discovery")
    invent.add_argument("cycles", nargs="?", type=int, default=1)
    prove = commands.add_parser("prove", help="formally verify a mathematical statement")
    prove.add_argument("statement", nargs="+")
    prove.add_argument(
        "--mode",
        choices=("auto", "algebra", "induction", "inequality", "contradiction"),
        default="auto",
    )
    commands.add_parser("benchmark", help="run the five-tier offline proof benchmark")
    commands.add_parser("export", help="save JSON, OBJ, and theorem snapshots")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    brain = _load_brain()

    if args.command == "ingest":
        results = ingest_books(brain, args.books)
        brain.save_state(STATE_PATH)
        if not results:
            print(f"No .txt, .md, or .pdf books found in {args.books}.")
        for result in results:
            print(f"{result['status']}: {result['file']}")
        return 0

    if args.command == "ask":
        print(STEMReasoner(brain).format_solution(" ".join(args.question)))
        return 0

    if args.command == "curious":
        if args.top_k < 1:
            raise ValueError("--top-k must be at least 1.")
        for index, target in enumerate(brain.get_curiosity_targets(args.top_k), 1):
            print(f"{index}. {target['question']}\n   Gap: {target['reason']}")
        return 0

    if args.command == "invent":
        results = MathInventor(brain, THEOREM_PATH).run_cycles(args.cycles)
        for result in results:
            print(f"Invented {result['system']['name']}: {result['system']['formula']}")
            for theorem in result["theorems"]:
                status = (
                    f"proven (score {theorem['score']:.2f}, node {theorem['theorem_id']})"
                    if theorem["theorem_id"]
                    else theorem["verification"]["reason"]
                )
                print(f"- {theorem['conjecture']}: {status}")
        brain.save_state(STATE_PATH)
        return 0

    if args.command == "prove":
        statement = " ".join(args.statement)
        engine = ProofEngine(brain)
        result = engine.prove(statement, mode=args.mode)
        proof_path = engine.export_proof_3d()
        print(f"Statement: {statement}")
        for index, step in enumerate(result["steps"], 1):
            print(f"{index}. {step}")
        print(
            f"Result: {'PROVEN' if result['proven'] else 'NOT PROVEN'}; "
            f"nodes explored: {result['nodes_explored']}; proof graph: {proof_path}"
        )
        if result.get("reason"):
            print(f"Reason: {result['reason']}")
        return 0 if result["proven"] else 1

    if args.command == "benchmark":
        results = run_benchmark(brain, SNAPSHOT_DIR)
        return 0 if all(result["proven"] for result in results) else 1

    if args.command == "export":
        brain.save_state(STATE_PATH)
        export_brain_to_obj(brain, OBJ_PATH)
        if not THEOREM_PATH.exists():
            THEOREM_PATH.parent.mkdir(parents=True, exist_ok=True)
            THEOREM_PATH.write_text("# Discovered Theorems\n\n", encoding="utf-8")
        print(f"Saved state: {STATE_PATH}")
        print(f"Exported mesh: {OBJ_PATH}")
        print(f"Theorem log: {THEOREM_PATH}")
        return 0

    raise AssertionError(f"Unhandled command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
