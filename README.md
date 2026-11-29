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
python agent.py export
```

Put `.txt`, `.md`, or `.pdf` books in `books/`; `books/sample_stem.md` is a
starter example. Ingestion extracts STEM vocabulary, definitions, formulas,
and theorem dependencies. Re-running ingestion skips unchanged files.

The brain resumes from `brain_snapshots/brain_state.json`, including snapshots
written by the original version. Export writes the JSON state, solid Wavefront
mesh `brain_snapshots/brain_state.obj`, and theorem log
`brain_snapshots/discovered_theorems.md`. The daily GitHub Actions workflow
ingests local books, runs an invention cycle, and commits updated snapshots.
