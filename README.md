# Offline Neuro-Symbolic STEM Discovery Agent

An offline STEM assistant built on the existing spatial spiking neural network.
It ingests local notes and books, tracks concepts, axioms, and theorems in a 3D
graph, answers algebra questions with SymPy verification, asks about knowledge
gaps, and invents and proves algebraic identities without external AI APIs.
The local reasoner also verifies propositional derivations and performs exact
symbolic calculus operations.

## Setup and CLI

```bash
python -m pip install -r requirements.txt
python agent.py ingest
python agent.py ask "solve x^2 = 4"
python agent.py curious
python agent.py invent 1
python agent.py prove "x**2 - 1 = (x - 1)*(x + 1)"
python agent.py prove "For Peano numbers a: a + S(S(S(S(S(S(S(S(S(S(0)))))))))) = S(S(S(S(S(S(S(S(S(S(a))))))))))" --long
python agent.py prove "For Peano numbers a: a + S(S(S(S(S(0))))) = S(S(S(S(S(a)))))" --essay
python agent.py essay "For Peano numbers a: a + S(S(S(S(S(0))))) = S(S(S(S(S(a)))))"
python agent.py essay group_theory
python agent.py prove "x**2 >= 0" --mode inequality
python agent.py benchmark
python agent.py explore group_theory --cycles 25
python agent.py explore boolean_lattice --cycles 25
python agent.py research --sessions 1
python agent.py export
```

Put `.txt`, `.md`, or `.pdf` books in `books/`; `books/sample_stem.md` is a
starter example. Ingestion extracts STEM vocabulary, definitions, formulas,
and theorem dependencies. Re-running ingestion skips unchanged files. The
autonomous research command chooses a postulate domain from local curiosity
frontiers, proves or falsifies formal leads, consolidates spatial pathways, and
appends a timestamped entry to `brain_snapshots/research_journal.md`.

The brain resumes from `brain_snapshots/brain_state.json`, including snapshots
written by the original version. Export writes the JSON state, solid Wavefront
mesh `brain_snapshots/brain_state.obj`, and theorem log
`brain_snapshots/discovered_theorems.md`. The GitHub Actions workflow runs the
offline research loop every six hours and commits updated snapshots to `main`.

The offline proof engine translates supported natural-language and symbolic
prompts into a typed `ProofSpec` (`algebra`, `inequality`, `boolean`,
`number_theory`, or `induction`) before solving. It uses SymPy and multi-theory
Z3, reports models for falsified claims, keeps proven lemmas in
`brain_snapshots/lemma_bank.json`, and exports a dedicated proof-search mesh to
`brain_snapshots/proof_tree.obj`. Custom postulate domains use a bounded
bidirectional beam planner with a structural and spatial heuristic; conjuncts
and equality chains are decomposed into independently checked subgoals. Add
`--long` to save a detailed Markdown proof to
`brain_snapshots/latest_proof.md`. `agent.py essay <theorem-or-domain>` writes
a 1,500+ word evidence-based paper to `brain_snapshots/essay_output.md` and a
companion LaTeX source; `--out` selects a different Markdown path and `--no-tex`
omits LaTeX. Domain essays include local verified theorem clusters and bounded
Z3 finite-model checks of individual postulate omissions. `--essay` on `prove`
generates the same paper from that proof trace. `python benchmark.py` runs seven challenges,
including the 12-variable 3-SAT frontier and a sixteen-step Peano derivation, and
exports a 3D proof graph per tier.

`agent.py explore [group_theory|boolean_lattice|peano_arithmetic|twisted_magma]` performs
offline equational discovery using only that domain's explicit postulates and
lemmas previously certified from the same postulates. It writes the 3D proof
ladder to `brain_snapshots/theory_ladder.obj`.
