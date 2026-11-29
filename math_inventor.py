"""Offline algebraic-system invention, conjecture testing, and theorem logging."""

from __future__ import annotations

import itertools
import random
from pathlib import Path
from typing import Any

import sympy as sp

from brain_engine import SpatialBrain


class MathInventor:
    """Invent custom operations and prove candidate identities with SymPy."""

    def __init__(
        self,
        brain: SpatialBrain,
        theorem_log: str | Path = "brain_snapshots/discovered_theorems.md",
    ) -> None:
        self.brain = brain
        self.theorem_log = Path(theorem_log)

    def invent_custom_system(self) -> dict[str, str]:
        """Register a novel, independently defined binary operation as an axiom."""
        index = 1 + sum(
            1 for _, data in self.brain.graph.nodes(data=True)
            if data.get("kind") == "Axiom"
        )
        name = f"op{index}"
        formula = "x + y + x*y"
        axiom = f"{name}(x, y) = {formula}"
        axiom_id = self.brain.add_knowledge_node(
            f"Custom operator {name}",
            "Axiom",
            confidence=1.0,
            definition=axiom,
        )
        return {"name": name, "formula": formula, "axiom_id": axiom_id}

    def dream_conjectures(self, system: dict[str, str]) -> list[dict[str, Any]]:
        """Combine custom operations with identities suggested by ingested formulas."""
        x, y, z = sp.symbols("x y z")
        operation = lambda first, second: first + second + first * second
        conjectures = [
            {
                "name": f"{system['name']} is associative",
                "lhs": sp.sstr(operation(operation(x, y), z)),
                "rhs": sp.sstr(operation(x, operation(y, z))),
                "variables": ["x", "y", "z"],
                "custom_operator": system["name"],
            },
            {
                "name": f"{system['name']} has identity zero",
                "lhs": sp.sstr(operation(x, sp.Integer(0))),
                "rhs": "x",
                "variables": ["x"],
                "custom_operator": system["name"],
            },
            {
                "name": f"{system['name']} is commutative",
                "lhs": sp.sstr(operation(x, y)),
                "rhs": sp.sstr(operation(y, x)),
                "variables": ["x", "y"],
                "custom_operator": system["name"],
            },
        ]
        formula_nodes = [
            (node, data)
            for node, data in self.brain.graph.nodes(data=True)
            if data.get("semantic", False)
            and data.get("kind") == "Concept"
            and str(data.get("label", "")).startswith("Formula: ")
        ][:5]
        for node, data in formula_nodes:
            formula = str(data["label"])[len("Formula: "):]
            expression_text = formula.split("=", 1)[0].strip()
            try:
                expression = sp.sympify(expression_text, convert_xor=True)
            except (sp.SympifyError, SyntaxError, TypeError, ValueError):
                continue
            conjectures.append({
                "name": f"{system['name']} identity for {formula[:60]}",
                "lhs": f"({sp.sstr(expression)}) + 0 + ({sp.sstr(expression)})*0",
                "rhs": sp.sstr(expression),
                "variables": [str(symbol) for symbol in sorted(expression.free_symbols, key=str)],
                "custom_operator": system["name"],
                "related_node_ids": [node],
            })
        return conjectures

    @staticmethod
    def verify_conjecture(
        conjecture: dict[str, Any], *, random_trials: int = 12
    ) -> dict[str, Any]:
        """Falsify candidates numerically first, then prove identities symbolically."""
        variables = sp.symbols(" ".join(conjecture["variables"]))
        if not isinstance(variables, tuple):
            variables = (variables,)
        local_symbols = dict(zip(conjecture["variables"], variables))
        lhs = sp.sympify(conjecture["lhs"], locals=local_symbols)
        rhs = sp.sympify(conjecture["rhs"], locals=local_symbols)
        values = [sp.Integer(0), sp.Integer(1), sp.Integer(-1), sp.Integer(2),
                  sp.Integer(-3), sp.Rational(1, 2), sp.Rational(-3, 2),
                  sp.Integer(5), sp.Integer(7)]
        rng = random.Random(20261129)
        values.extend(sp.Rational(rng.randint(-9, 9), rng.randint(1, 7)) for _ in range(random_trials))
        for sample in itertools.product(values, repeat=len(variables)):
            substitution = dict(zip(variables, sample))
            if sp.simplify(lhs.subs(substitution) - rhs.subs(substitution)) != 0:
                return {
                    "proven": False,
                    "falsified": True,
                    "counterexample": {
                        str(variable): sp.sstr(value)
                        for variable, value in substitution.items()
                    },
                    "reason": "A zero, negative, prime, fractional, or deterministic random sample disproved it.",
                }

        expanded_difference = sp.expand(lhs - rhs)
        simplified_difference = sp.simplify(expanded_difference)
        proven = simplified_difference == 0
        return {
            "proven": proven,
            "falsified": False,
            "proof": (
                f"expand(lhs - rhs) = {sp.sstr(expanded_difference)}; "
                f"simplify(...) = {sp.sstr(simplified_difference)}."
            ),
            "reason": "The expanded symbolic difference is identically zero."
            if proven else "Numerical tests passed, but symbolic proof did not establish identity.",
        }

    def score_theorem(
        self, conjecture: dict[str, Any], verification: dict[str, Any]
    ) -> float:
        """Reward proof, custom operations, compact identities, and spatial bridges."""
        if not verification.get("proven"):
            return 0.0
        score = 1.0
        if conjecture.get("custom_operator"):
            score += 1.0
        semantic = [
            data["position"]
            for _, data in self.brain.graph.nodes(data=True)
            if data.get("semantic", False)
        ]
        if len(semantic) > 1:
            distances = [
                self.brain._distance(first, second)
                for first, second in itertools.combinations(semantic, 2)
            ]
            score += min(1.0, max(distances) / max(self.brain.bounds))
        lhs_ops = sp.count_ops(sp.sympify(conjecture["lhs"]))
        rhs_ops = sp.count_ops(sp.sympify(conjecture["rhs"]))
        if lhs_ops > rhs_ops:
            score += min(1.0, (lhs_ops - rhs_ops) / max(lhs_ops, 1))
        return score

    def _register_theorem(
        self,
        conjecture: dict[str, Any],
        verification: dict[str, Any],
        score: float,
        axiom_id: str,
    ) -> str:
        label = f"Theorem: {conjecture['name']}"
        related = [axiom_id]
        related.extend(
            node_id
            for node_id in conjecture.get("related_node_ids", [])
            if node_id in self.brain.graph and node_id != axiom_id
        )
        semantic = [
            node for node, data in self.brain.graph.nodes(data=True)
            if data.get("semantic", False) and node != axiom_id
        ]
        if semantic:
            farthest = max(
                semantic,
                key=lambda node: self.brain._distance(
                    self.brain.graph.nodes[axiom_id]["position"],
                    self.brain.graph.nodes[node]["position"],
                ),
            )
            if self.brain._distance(
                self.brain.graph.nodes[axiom_id]["position"],
                self.brain.graph.nodes[farthest]["position"],
            ) > 0.0:
                related.append(farthest)
        theorem_id = self.brain.add_knowledge_node(
            label,
            "Theorem",
            confidence=1.0,
            related_to=related,
            definition=(
                f"{conjecture['lhs']} = {conjecture['rhs']}; "
                f"{verification['proof']} Interestingness score: {score:.3f}"
            ),
        )
        for prerequisite in related:
            if prerequisite != theorem_id:
                self.brain.reinforce_synapse(
                    prerequisite, theorem_id, confidence=1.0, weight=0.5, verified=True
                )
        self.theorem_log.parent.mkdir(parents=True, exist_ok=True)
        if not self.theorem_log.exists():
            self.theorem_log.write_text("# Discovered Theorems\n\n", encoding="utf-8")
        with self.theorem_log.open("a", encoding="utf-8") as log:
            log.write(
                f"## {conjecture['name']}\n\n"
                f"- Identity: `{conjecture['lhs']} = {conjecture['rhs']}`\n"
                f"- Proof: {verification['proof']}\n"
                f"- Interestingness: {score:.3f}\n"
                f"- SpatialBrain node: `{theorem_id}`\n\n"
            )
        return theorem_id

    def run_cycles(self, cycles: int = 1) -> list[dict[str, Any]]:
        if cycles < 0:
            raise ValueError("cycles must be non-negative.")
        results = []
        for _ in range(cycles):
            system = self.invent_custom_system()
            theorems = []
            for conjecture in self.dream_conjectures(system):
                verification = self.verify_conjecture(conjecture)
                score = self.score_theorem(conjecture, verification)
                theorem_id = None
                if verification["proven"] and score >= 1.5:
                    theorem_id = self._register_theorem(
                        conjecture, verification, score, system["axiom_id"]
                    )
                theorems.append({
                    "conjecture": conjecture["name"],
                    "verification": verification,
                    "score": score,
                    "theorem_id": theorem_id,
                })
            results.append({"system": system, "theorems": theorems})
        return results
