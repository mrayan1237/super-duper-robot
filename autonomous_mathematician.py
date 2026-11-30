"""Offline, curiosity-guided research sessions over local postulate domains."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from brain_engine import SpatialBrain
from essay_writer import EssaySynthesizer
from export_3d import export_brain_to_obj
from problem_parser import ProofSpec
from proof_engine import LemmaBank, ProofEngine
from theory_explorer import TheoryExplorer

DOMAINS = (
    "group_theory",
    "peano_arithmetic",
    "boolean_lattice",
    "twisted_magma",
)
SPIKE_PATTERNS = (b"SPATIAL BRAIN", b"LEARN PATHWAYS", b"SPIKING NETWORK")


class AutonomousMathematician:
    """Run bounded, self-directed theorem exploration without external services."""

    def __init__(
        self,
        snapshot_dir: str | Path = "brain_snapshots",
        *,
        cycles: int = 40,
        curiosity_top_k: int = 8,
    ) -> None:
        if cycles < 0:
            raise ValueError("cycles must be non-negative.")
        if curiosity_top_k < 1:
            raise ValueError("curiosity_top_k must be positive.")
        self.snapshot_dir = Path(snapshot_dir)
        self.state_path = self.snapshot_dir / "brain_state.json"
        self.lemma_path = self.snapshot_dir / "lemma_bank.json"
        self.journal_path = self.snapshot_dir / "research_journal.md"
        self.cycles = cycles
        self.curiosity_top_k = curiosity_top_k
        self.brain = (
            SpatialBrain.load_state(self.state_path)
            if self.state_path.exists()
            else SpatialBrain()
        )
        self.lemma_bank = LemmaBank(self.lemma_path)

    @staticmethod
    def _normalized_statement(statement: str) -> str:
        return re.sub(r"\s+", " ", statement).strip().casefold()

    def _domain_frontier(
        self, domain: str, curiosity: list[dict[str, Any]]
    ) -> tuple[float, int, int]:
        semantic_nodes = [
            data
            for _, data in self.brain.graph.nodes(data=True)
            if data.get("semantic")
        ]
        domain_nodes = [
            data
            for data in semantic_nodes
            if domain in str(data.get("label", "")).casefold()
            or f"[{domain}]" in str(data.get("definition", "")).casefold()
        ]
        open_score = 0.0
        for target in curiosity:
            node_id = target.get("node_id")
            if node_id not in self.brain.graph:
                continue
            node = self.brain.graph.nodes[node_id]
            if (
                domain in str(node.get("label", "")).casefold()
                or f"[{domain}]" in str(node.get("definition", "")).casefold()
            ):
                open_score += float(target.get("score", 0.0))
        theorem_count = sum(
            entry.get("verified") is True
            and entry.get("proof_kind") == "equational_rewrite"
            and entry.get("domain") == domain
            for entry in self.lemma_bank.lemmas.values()
        )
        saturation_bonus = 1.0 / (1 + theorem_count)
        frontier_density = open_score / max(1, len(domain_nodes))
        return frontier_density + saturation_bonus, theorem_count, len(domain_nodes)

    def _stalled_domain(self) -> str | None:
        """Return the last domain when its most recent session found no theorem."""
        if not self.journal_path.exists():
            return None
        sessions = re.split(
            r"(?m)^## Research session\s+—\s+",
            self.journal_path.read_text(encoding="utf-8"),
        )
        if len(sessions) < 2:
            return None
        latest = sessions[-1]
        domain_match = re.search(r"\*\*Selected domain:\*\* `([^`]+)`", latest)
        theorem_match = re.search(
            r"\*\*Theorems proven this session:\*\* (\d+)", latest
        )
        if domain_match and theorem_match and int(theorem_match.group(1)) == 0:
            return domain_match.group(1)
        return None

    def choose_domain(
        self,
    ) -> tuple[str, list[dict[str, Any]], dict[str, dict[str, int | float]]]:
        """Prefer the largest domain-specific curiosity frontier and low saturation."""
        curiosity = self.brain.get_curiosity_targets(self.curiosity_top_k)
        stalled_domain = self._stalled_domain()
        scores: dict[str, dict[str, int | float]] = {}
        for domain in DOMAINS:
            score, theorem_count, neuron_count = self._domain_frontier(
                domain, curiosity
            )
            scores[domain] = {
                "score": score,
                "verified_theorems": theorem_count,
                "domain_neurons": neuron_count,
            }
        eligible_domains = [
            domain for domain in DOMAINS if domain != stalled_domain
        ] or list(DOMAINS)
        selected = max(
            eligible_domains,
            key=lambda domain: (
                float(scores[domain]["score"]),
                -int(scores[domain]["verified_theorems"]),
                domain,
            ),
        )
        return selected, curiosity, scores

    @staticmethod
    def _candidate_statement(
        target: dict[str, Any], brain: SpatialBrain, domain: str
    ) -> str | None:
        node_id = target.get("node_id")
        if node_id not in brain.graph:
            return None
        node = brain.graph.nodes[node_id]
        label = str(node.get("label", "")).strip()
        definition = str(node.get("definition", "")).casefold()
        if domain not in label.casefold() and f"[{domain}]" not in definition:
            return None
        for prefix in ("Theorem: ", "Lemma: "):
            if label.startswith(prefix):
                label = label[len(prefix) :]
                break
        if label.casefold().startswith(f"{domain}:"):
            label = label[len(domain) + 1 :].strip()
        if "=" not in label:
            return None
        return label

    @staticmethod
    def _proof_spec(domain: str, statement: str) -> ProofSpec:
        excluded = {"inv", "s", "e", "true", "false", "and", "or", "not"}
        names = {
            name
            for name in re.findall(r"\b[A-Za-z][A-Za-z0-9_]*\b", statement)
            if name.casefold() not in excluded
        }
        variable_type = {
            "group_theory": "Real",
            "peano_arithmetic": "Int",
            "boolean_lattice": "Bool",
            "twisted_magma": "Real",
        }[domain]
        return ProofSpec(
            domain=domain,
            variables={name: variable_type for name in sorted(names)},
            assumptions=[],
            goal=statement,
        )

    def _prove_curiosity_candidates(
        self,
        domain: str,
        curiosity: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
        engine = ProofEngine(
            self.brain,
            lemma_bank=self.lemma_bank,
            lemma_path=self.lemma_path,
            snapshot_dir=self.snapshot_dir,
            auto_sync=False,
        )
        attempts: list[dict[str, Any]] = []
        countermodels: list[dict[str, Any]] = []
        seen: set[str] = set()
        countermodel_nodes: list[str] = []
        candidates = [
            (target, self._candidate_statement(target, self.brain, domain))
            for target in curiosity
        ]
        if domain == "twisted_magma":
            candidates.extend(
                [
                    (
                        {
                            "question": "Can the sole twisted-medial postulate force commutativity?"
                        },
                        "x * y = y * x",
                    ),
                    (
                        {
                            "question": "Can the sole twisted-medial postulate force idempotence?"
                        },
                        "x * x = x",
                    ),
                ]
            )
        for target, statement in candidates:
            if statement is None:
                continue
            normalized = self._normalized_statement(statement)
            if normalized in seen:
                continue
            seen.add(normalized)
            spec = self._proof_spec(domain, statement)
            result = engine.prove(spec)
            attempts.append(
                {
                    "question": target.get("question", ""),
                    "statement": statement,
                    "proven": bool(result["proven"]),
                    "reason": result.get("reason", ""),
                    "theorem_id": result.get("theorem_id"),
                    "depth": int(result.get("depth", 0)),
                    "steps": result.get("steps", []),
                    "postulates": result.get("postulates", []),
                }
            )
            finite_model = result.get("finite_magma_check")
            if finite_model and finite_model.get("status") == "counterexample":
                countermodels.append(finite_model)
                axiom_nodes = [
                    node_id
                    for node_id, data in self.brain.graph.nodes(data=True)
                    if data.get("semantic")
                    and data.get("kind") == "Axiom"
                    and str(data.get("label", "")).startswith(f"{domain}:")
                ]
                witness_node = self.brain.add_knowledge_node(
                    (
                        f"Finite countermodel: {domain}: {statement} "
                        f"(order {finite_model['order']})"
                    ),
                    "Concept",
                    confidence=1.0,
                    related_to=axiom_nodes,
                    definition=(
                        f"Z3 finite countermodel to {statement}; assignment "
                        f"{finite_model['counterexample_assignment']}; "
                        f"multiplication table {finite_model['multiplication_table']}."
                    ),
                )
                countermodel_nodes.append(witness_node)
        return attempts, countermodels, countermodel_nodes

    def _consolidate_spiking(self) -> None:
        for pattern in SPIKE_PATTERNS[:1]:
            for byte in pattern:
                active_bits = [
                    self.brain.input_neurons[bit]
                    for bit in range(8)
                    if byte & (1 << (7 - bit))
                ]
                self.brain.step(active_bits)
                self.brain.step()

    def _synthesize_major_theorem(
        self, domain: str, exploration: dict[str, Any]
    ) -> Path | None:
        major = next(
            (
                theorem
                for theorem in sorted(
                    exploration["theorems"],
                    key=lambda item: int(item.get("depth", 0)),
                    reverse=True,
                )
                if int(theorem.get("depth", 0)) >= 3
            ),
            None,
        )
        if major is None:
            return None
        statement = str(major["statement"])
        spec = self._proof_spec(domain, statement)
        engine = ProofEngine(
            self.brain,
            lemma_bank=self.lemma_bank,
            lemma_path=self.lemma_path,
            snapshot_dir=self.snapshot_dir,
            auto_sync=False,
        )
        proof_result = engine.prove(spec)
        if not proof_result["proven"]:
            return None
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        output = self.snapshot_dir / f"research_{domain}_{timestamp}.md"
        EssaySynthesizer(
            self.brain,
            lemma_bank=self.lemma_bank,
            snapshot_dir=self.snapshot_dir,
        ).synthesize(
            statement,
            domain=domain,
            proof_result=proof_result,
            proof_spec=spec.to_dict(),
            output_path=output,
            write_tex=False,
        )
        return output

    def run_session(self) -> dict[str, Any]:
        """Explore one selected domain, verify formal leads, consolidate, and journal."""
        self.snapshot_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(timezone.utc).isoformat()
        before_neurons = self.brain.graph.number_of_nodes()
        before_synapses = self.brain.graph.number_of_edges()
        before_spikes = self.brain.total_spikes
        before_concepts = {
            str(data.get("label", ""))
            for _, data in self.brain.graph.nodes(data=True)
            if data.get("semantic") and data.get("kind") == "Concept"
        }
        domain, curiosity, domain_scores = self.choose_domain()
        exploration = TheoryExplorer(
            self.brain,
            lemma_bank=self.lemma_bank,
            lemma_path=self.lemma_path,
            snapshot_dir=self.snapshot_dir,
        ).explore(domain, cycles=self.cycles)
        attempts, countermodels, countermodel_nodes = self._prove_curiosity_candidates(
            domain, curiosity
        )
        session_theorems = list(exploration["theorems"])
        known_statements = {
            self._normalized_statement(str(theorem["statement"]))
            for theorem in session_theorems
        }
        for attempt in attempts:
            normalized = self._normalized_statement(attempt["statement"])
            if attempt["proven"] and normalized not in known_statements:
                session_theorems.append(
                    {
                        "statement": attempt["statement"],
                        "depth": attempt["depth"],
                        "steps": attempt["steps"],
                        "postulates": attempt["postulates"],
                        "source": "curiosity-derived proof",
                    }
                )
                known_statements.add(normalized)
        related_nodes = list(dict.fromkeys(countermodel_nodes))
        related_nodes.extend(
            str(target["node_id"])
            for target in curiosity
            if target.get("node_id") in self.brain.graph
        )
        related_nodes.extend(
            node_id
            for node_id, data in self.brain.graph.nodes(data=True)
            if data.get("semantic")
            and data.get("kind") == "Axiom"
            and str(data.get("label", "")).startswith(f"{domain}:")
        )
        frontier_node = self.brain.add_knowledge_node(
            f"Research frontier: {domain} ({timestamp})",
            "Concept",
            confidence=0.8,
            related_to=related_nodes,
            definition=(
                f"Offline research session for {domain}; inspected "
                f"{len(curiosity)} curiosity questions, proved "
                f"{len(session_theorems)} new lemmas, and found "
                f"{len(countermodels)} finite countermodels."
            ),
        )
        related_nodes.append(frontier_node)
        self._consolidate_spiking()
        for source in related_nodes:
            if source != frontier_node and source in self.brain.graph:
                self.brain.reinforce_synapse(
                    source,
                    frontier_node,
                    confidence=1.0,
                    weight=0.25,
                    verified=True,
                )
                self.brain.reinforce_synapse(
                    frontier_node,
                    source,
                    confidence=1.0,
                    weight=0.25,
                    verified=True,
                )

        self.brain.save_state(self.state_path)
        export_brain_to_obj(self.brain, self.snapshot_dir / "brain_state.obj")
        concepts_after = {
            str(data.get("label", ""))
            for _, data in self.brain.graph.nodes(data=True)
            if data.get("semantic") and data.get("kind") == "Concept"
        }
        new_concepts = sorted(
            label
            for label in concepts_after - before_concepts
            if not label.startswith(("Finite countermodel:", "Research frontier:"))
        )
        monograph = self._synthesize_major_theorem(
            domain, {**exploration, "theorems": session_theorems}
        )
        self.brain.save_state(self.state_path)
        export_brain_to_obj(self.brain, self.snapshot_dir / "brain_state.obj")

        result = {
            "timestamp": timestamp,
            "domain": domain,
            "domain_scores": domain_scores,
            "curiosity_questions": [
                str(item.get("question", "")) for item in curiosity
            ],
            "invented_concepts": new_concepts,
            "research_frontier_node": frontier_node,
            "theorems": session_theorems,
            "proof_attempts": attempts,
            "finite_countermodels": countermodels,
            "neuron_growth": self.brain.graph.number_of_nodes() - before_neurons,
            "synapse_growth": self.brain.graph.number_of_edges() - before_synapses,
            "spikes_fired": self.brain.total_spikes - before_spikes,
            "total_neurons": self.brain.graph.number_of_nodes(),
            "total_synapses": self.brain.graph.number_of_edges(),
            "monograph": str(monograph) if monograph else None,
        }
        self._append_journal(result)
        return result

    def _append_journal(self, result: dict[str, Any]) -> None:
        if not self.journal_path.exists():
            self.journal_path.write_text(
                "# Autonomous Research Journal\n\n", encoding="utf-8"
            )
        with self.journal_path.open("a", encoding="utf-8") as journal:
            journal.write(f"## Research session — {result['timestamp']}\n\n")
            journal.write(f"- **Selected domain:** `{result['domain']}`\n")
            journal.write(
                f"- **Domain score:** {result['domain_scores'][result['domain']]['score']:.3f}; "
                f"verified domain lemmas: "
                f"{result['domain_scores'][result['domain']]['verified_theorems']}\n"
            )
            journal.write(
                f"- **Curiosity questions inspected:** "
                f"{len(result['curiosity_questions'])}\n"
            )
            journal.write(
                f"- **New concepts:** {', '.join(result['invented_concepts']) or 'none'}\n"
            )
            journal.write(
                f"- **Theorems proven this session:** " f"{len(result['theorems'])}\n"
            )
            for theorem in result["theorems"]:
                journal.write(
                    f"  - `{theorem['statement']}` (depth {theorem['depth']})\n"
                )
            journal.write(
                f"- **Curiosity-derived proof attempts:** "
                f"{len(result['proof_attempts'])}\n"
            )
            for attempt in result["proof_attempts"]:
                journal.write(
                    f"  - `{attempt['statement']}`: "
                    f"{'PROVEN' if attempt['proven'] else 'not proven'}"
                    f"{'; ' + attempt['reason'] if attempt['reason'] else ''}\n"
                )
            journal.write(
                f"- **Finite countermodels found:** "
                f"{len(result['finite_countermodels'])}\n"
            )
            for model in result["finite_countermodels"]:
                journal.write(
                    f"  - `{model['conjecture']}` at order {model['order']}; "
                    f"assignment `{model['counterexample_assignment']}`; "
                    f"table `{model['multiplication_table']}`\n"
                )
            journal.write(
                f"- **Brain growth:** {result['neuron_growth']} neurons, "
                f"{result['synapse_growth']} synapses; "
                f"{result['spikes_fired']} spikes consolidated "
                f"(totals: {result['total_neurons']} neurons, "
                f"{result['total_synapses']} synapses).\n"
            )
            journal.write(
                f"- **Research frontier neuron:** `{result['research_frontier_node']}`\n"
            )
            journal.write(f"- **3D exports:** `brain_state.obj`, `theory_ladder.obj`\n")
            if result["monograph"]:
                journal.write(
                    f"- **Major-theorem monograph:** `{result['monograph']}`\n"
                )
            journal.write("\n")

    def run(self, sessions: int = 1) -> list[dict[str, Any]]:
        if sessions < 1:
            raise ValueError("sessions must be at least one.")
        return [self.run_session() for _ in range(sessions)]
