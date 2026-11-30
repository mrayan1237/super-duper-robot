"""Unified offline CLI for local knowledge, STEM reasoning, and discovery."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from dataclasses import replace

from brain_engine import SpatialBrain
from export_3d import export_brain_to_obj
from knowledge_reader import ingest_books
from math_inventor import MathInventor
from proof_engine import ProofEngine
from problem_parser import parse_to_spec
from stem_reasoner import STEMReasoner
from benchmark import run_benchmark
from theory_explorer import AXIOM_PACKS, TheoryExplorer
from essay_writer import EssaySynthesizer
from autonomous_mathematician import AutonomousMathematician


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
        "--spec",
        action="store_true",
        help="show the normalized ProofSpec before solving (also shown by default)",
    )
    prove.add_argument(
        "--long",
        action="store_true",
        help="write a detailed hierarchical proof report to latest_proof.md",
    )
    prove.add_argument(
        "--essay",
        action="store_true",
        help="also synthesize an academic essay from the proof and local brain",
    )
    prove.add_argument(
        "--mode",
        choices=("auto", "prove", "unsat", "sat", "algebra", "induction", "inequality", "contradiction"),
        default="auto",
    )
    commands.add_parser("benchmark", help="run the seven-tier offline proof benchmark")
    explore = commands.add_parser(
        "explore", help="discover theorems from a theory's foundational postulates"
    )
    explore.add_argument(
        "domain",
        nargs="?",
        choices=tuple(AXIOM_PACKS),
        default="group_theory",
    )
    explore.add_argument("--cycles", type=int, default=25)
    essay = commands.add_parser(
        "essay", help="synthesize an offline academic essay from a theorem or domain"
    )
    essay.add_argument("topic", help="theorem prompt or a known theory domain")
    essay.add_argument("--domain", choices=tuple(AXIOM_PACKS))
    essay.add_argument("--out", default="brain_snapshots/essay_output.md")
    essay.add_argument("--no-tex", action="store_true", help="skip the companion LaTeX source")
    research = commands.add_parser(
        "research", help="run autonomous offline postulate-domain research sessions"
    )
    research.add_argument("--sessions", type=int, default=1)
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
        proof_spec = parse_to_spec(statement)
        if args.mode in {"prove", "unsat", "sat"}:
            proof_spec = replace(proof_spec, mode=args.mode)
        print("ProofSpec:")
        print(json.dumps(proof_spec.to_dict(), indent=2))
        engine = ProofEngine(brain)
        result = engine.prove(proof_spec)
        if args.long:
            engine.format_long_form_proof(result)
        if args.essay:
            essay_result = EssaySynthesizer(
                brain,
                lemma_bank=engine.lemma_bank,
                snapshot_dir=SNAPSHOT_DIR,
            ).synthesize(
                statement,
                domain=proof_spec.domain,
                proof_result=result,
                proof_spec=proof_spec.to_dict(),
            )
            print(
                f"Academic essay: {essay_result['markdown_path']} "
                f"({essay_result['word_count']} words, "
                f"~{essay_result['page_estimate']} pages)"
            )
            if essay_result["latex_path"]:
                print(f"LaTeX source: {essay_result['latex_path']}")
        proof_path = engine.export_proof_3d()
        print(f"Goal: {proof_spec.goal}")
        for index, step in enumerate(result["steps"], 1):
            print(f"{index}. {step}")
        finite_magma = result.get("finite_magma_check")
        if finite_magma and finite_magma.get("status") == "counterexample":
            print(
                f"Finite magma countermodel (order {finite_magma['order']}): "
                f"{finite_magma['counterexample_assignment']}"
            )
            print("Multiplication table (row i, column j is i * j):")
            for index, row in enumerate(finite_magma["multiplication_table"]):
                print(f"  {index}: {row}")
            print(
                "Conjecture values: "
                f"{finite_magma['conjecture_values']['lhs']} != "
                f"{finite_magma['conjecture_values']['rhs']}"
            )
        elif finite_magma and finite_magma.get("status") == "no_small_countermodel":
            print(
                f"No finite countermodel found for orders "
                f"{finite_magma['min_order']}..{finite_magma['max_order']}; "
                "this bounded result is not a universal proof."
            )
        elif finite_magma and finite_magma.get("status") == "inconclusive":
            print(f"Finite magma search inconclusive: {finite_magma['unknown_orders']}")
        if result.get("counterexample") and not finite_magma:
            label = "Witness" if proof_spec.mode == "sat" else "Counterexample"
            print(
                f"{label} found: "
                + ", ".join(
                    f"{key} = {value}"
                    for key, value in result["counterexample"].items()
                )
            )
        if result.get("unsat_core"):
            print(f"Unsat core: {', '.join(result['unsat_core'])}")
        outcome = (
            "WITNESS FOUND"
            if proof_spec.mode == "sat" and result["proven"]
            else "PROVEN"
            if result["proven"]
            else "NOT PROVEN"
        )
        print(
            f"Result: {outcome}; "
            f"nodes explored: {result['nodes_explored']}; proof graph: {proof_path}"
        )
        if result.get("reason"):
            print(f"Reason: {result['reason']}")
        if args.long:
            print(f"Long-form proof: {SNAPSHOT_DIR / 'latest_proof.md'}")
        return 0 if result["proven"] else 1

    if args.command == "benchmark":
        results = run_benchmark(brain, SNAPSHOT_DIR)
        return 0 if all(result["proven"] for result in results) else 1

    if args.command == "explore":
        if args.cycles < 0:
            raise ValueError("--cycles must be non-negative.")
        explorer = TheoryExplorer(brain)
        result = explorer.explore(args.domain, args.cycles)
        print(f"Domain: {result['domain']}")
        print("Loaded postulates only:")
        for postulate in result["postulates"]:
            print(f"- {postulate}")
        print("Invented concepts:")
        for concept in result["invented_concepts"]:
            print(f"- {concept}")
        print("Proven theorem ladder:")
        for theorem in result["theorems"]:
            print(
                f"- depth {theorem['depth']}: {theorem['statement']} "
                f"(interestingness {theorem['interestingness']:.3f})"
            )
            for index, step in enumerate(theorem["steps"], 1):
                print(
                    f"  {index}. {step['before']} --[{step['rule']}]--> "
                    f"{step['after']}"
                )
        print(f"Theory ladder: {result['ladder']}")
        print(f"Updated brain: {SNAPSHOT_DIR / 'brain_state.obj'}")
        print(f"Theorems discovered: {len(result['theorems'])}")
        return 0

    if args.command == "essay":
        is_domain_topic = args.topic in AXIOM_PACKS and (
            args.domain is None or args.domain == args.topic
        )
        synthesizer = EssaySynthesizer(brain, snapshot_dir=SNAPSHOT_DIR)
        proof_result = None
        proof_spec = None
        selected_domain = args.domain
        exploration_result = None
        if is_domain_topic:
            selected_domain = args.topic
            topic = f"Local theorem cluster for {selected_domain}"
        else:
            topic = args.topic
            proof_spec = parse_to_spec(args.topic)
            if selected_domain:
                proof_spec = replace(proof_spec, domain=selected_domain)
            selected_domain = proof_spec.domain
            engine = ProofEngine(brain)
            proof_result = engine.prove(proof_spec)
            print(
                f"Formal check: {'PROVEN' if proof_result['proven'] else 'NOT PROVEN'}"
            )
            if proof_result.get("reason"):
                print(f"Proof status: {proof_result['reason']}")
        essay_result = synthesizer.synthesize(
            topic,
            domain=selected_domain,
            proof_result=proof_result,
            proof_spec=proof_spec.to_dict() if proof_spec else None,
            exploration_result=exploration_result,
            output_path=args.out,
            write_tex=not args.no_tex,
        )
        for heading, count in essay_result["section_word_counts"].items():
            print(f"{heading}: {count} words")
        print(
            f"Essay: {essay_result['markdown_path']} | "
            f"{essay_result['word_count']} words | "
            f"estimated {essay_result['page_estimate']} pages"
        )
        if essay_result["latex_path"]:
            print(f"LaTeX source: {essay_result['latex_path']}")
        return 0

    if args.command == "research":
        results = AutonomousMathematician(
            snapshot_dir=SNAPSHOT_DIR,
            cycles=40,
        ).run(args.sessions)
        for index, result in enumerate(results, 1):
            print(
                f"Session {index}: {result['domain']} | "
                f"{len(result['theorems'])} theorems | "
                f"{result['neuron_growth']:+} neurons | "
                f"{result['synapse_growth']:+} synapses"
            )
            print(
                f"Concepts: {', '.join(result['invented_concepts']) or 'none'}; "
                f"finite countermodels: {len(result['finite_countermodels'])}"
            )
            if result["monograph"]:
                print(f"Major theorem monograph: {result['monograph']}")
        print(f"Research journal: {SNAPSHOT_DIR / 'research_journal.md'}")
        return 0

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
