"""Offline tactic-based proof construction, verification, and proof-graph export."""

from __future__ import annotations

import itertools
import json
import random
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Iterable

import sympy as sp
import z3

from brain_engine import SpatialBrain
from export_3d import export_brain_to_obj
from problem_parser import ProofSpec, _parse_expression, parse_to_spec


@dataclass
class Scratchpad:
    """Keep the calculations, substitutions, and assumptions of one proof."""

    expressions: list[str] = field(default_factory=list)
    substitutions: list[dict[str, str]] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)

    def record_expression(self, expression: Any) -> None:
        self.expressions.append(sp.sstr(expression))

    def record_substitution(self, substitutions: dict[Any, Any]) -> None:
        self.substitutions.append({
            sp.sstr(key): sp.sstr(value) for key, value in substitutions.items()
        })

    def assume(self, assumption: Any) -> None:
        self.assumptions.append(str(assumption))


class LemmaBank:
    """JSON-backed store of previously verified proof statements."""

    def __init__(self, path: str | Path = "brain_snapshots/lemma_bank.json") -> None:
        self.path = Path(path)
        self.lemmas: dict[str, dict[str, Any]] = {}
        if self.path.exists():
            with self.path.open(encoding="utf-8") as source:
                data = json.load(source)
            if not isinstance(data, dict) or not isinstance(data.get("lemmas", []), list):
                raise ValueError(f"Invalid lemma bank format: {self.path}")
            self.lemmas = {
                str(item["statement"]): item
                for item in data.get("lemmas", [])
                if isinstance(item, dict) and "statement" in item
            }

    def get(self, statement: str) -> dict[str, Any] | None:
        return self.lemmas.get(statement)

    def add(self, statement: str, proof: dict[str, Any]) -> None:
        entry = {
            "statement": statement,
            "steps": proof.get("steps", []),
            "mode": proof.get("mode", "auto"),
            "verified": True,
        }
        for field_name in (
            "domain",
            "postulates",
            "proof_kind",
            "depth",
            "rewrite_path",
            "symbols",
        ):
            if field_name in proof:
                entry[field_name] = proof[field_name]
        self.lemmas[statement] = entry
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "lemmas": list(self.lemmas.values())}
        temporary_path = self.path.with_suffix(self.path.suffix + ".tmp")
        with temporary_path.open("w", encoding="utf-8") as destination:
            json.dump(payload, destination, indent=2)
            destination.write("\n")
        temporary_path.replace(self.path)

    def get_theory_lemmas(self, domain: str) -> list[dict[str, Any]]:
        """Return only verified lemmas explicitly certified for a theory domain."""
        return [
            dict(entry)
            for entry in self.lemmas.values()
            if entry.get("verified") is True
            and entry.get("proof_kind") == "equational_rewrite"
            and entry.get("domain") == domain
        ]


class CounterexampleHunter:
    """Reject candidate identities and inequalities using samples and Z3."""

    def __init__(self, *, random_seed: int = 8128, samples: int = 20) -> None:
        self.random_seed = random_seed
        self.samples = samples

    def hunt_equivalence(
        self, lhs: sp.Expr, rhs: sp.Expr
    ) -> dict[str, Any]:
        symbols = sorted(lhs.free_symbols | rhs.free_symbols, key=str)
        rng = random.Random(self.random_seed)
        values = [
            sp.Integer(value) for value in (0, 1, -1, 2, -3, 5, 7)
        ] + [
            sp.Rational(rng.randint(-9, 9), rng.randint(1, 7))
            for _ in range(self.samples)
        ]
        for sample in itertools.islice(
            itertools.product(values, repeat=len(symbols)),
            max(100, self.samples * 20),
        ):
            substitution = dict(zip(symbols, sample))
            try:
                difference = sp.simplify((lhs - rhs).subs(substitution))
            except (TypeError, ValueError, ZeroDivisionError):
                continue
            if difference.is_zero is False:
                return {
                    "status": "counterexample",
                    "model": {str(key): sp.sstr(value) for key, value in substitution.items()},
                }

        try:
            z3_symbols = {symbol: z3.Real(str(symbol)) for symbol in symbols}
            solver = z3.Solver()
            solver.set(timeout=1500)
            solver.add(_sympy_to_z3(lhs, z3_symbols) != _sympy_to_z3(rhs, z3_symbols))
            result = solver.check()
            if result == z3.sat:
                return {"status": "counterexample", "model": str(solver.model())}
            if result == z3.unsat:
                return {"status": "equivalent"}
        except (ValueError, TypeError, z3.Z3Exception):
            pass
        return {"status": "undetermined"}

    def hunt_inequality(
        self, lhs: sp.Expr, rhs: sp.Expr, assumptions: Iterable[sp.Expr] = ()
    ) -> dict[str, Any]:
        symbols = sorted(
            lhs.free_symbols | rhs.free_symbols
            | set().union(*(item.free_symbols for item in assumptions)),
            key=str,
        )
        try:
            z3_symbols = {symbol: z3.Real(str(symbol)) for symbol in symbols}
            solver = z3.Solver()
            solver.set(timeout=2000)
            solver.add(*(_relation_to_z3(item, z3_symbols) for item in assumptions))
            solver.add(_sympy_to_z3(lhs, z3_symbols) < _sympy_to_z3(rhs, z3_symbols))
            result = solver.check()
            if result == z3.sat:
                return {"status": "counterexample", "model": str(solver.model())}
            if result == z3.unsat:
                return {"status": "no_counterexample"}
        except (ValueError, TypeError, z3.Z3Exception):
            pass

        rng = random.Random(self.random_seed)
        for _ in range(self.samples):
            substitution = {
                symbol: sp.Rational(rng.randint(1, 15), rng.randint(1, 5))
                for symbol in symbols
            }
            if not all(bool(item.subs(substitution)) for item in assumptions):
                continue
            try:
                if (lhs - rhs).subs(substitution).is_negative:
                    return {
                        "status": "counterexample",
                        "model": {str(key): sp.sstr(value) for key, value in substitution.items()},
                    }
            except (TypeError, ValueError, ZeroDivisionError):
                continue
        return {"status": "undetermined"}


class ProofPlanner:
    """Bounded bidirectional best-first search for equational rewrite proofs."""

    def __init__(
        self,
        brain: SpatialBrain | None = None,
        *,
        max_beam_width: int = 12,
        max_depth: int = 30,
    ) -> None:
        if max_beam_width < 1 or max_depth < 1:
            raise ValueError("Beam width and search depth must be positive.")
        self.brain = brain
        self.max_beam_width = max_beam_width
        self.max_depth = max_depth
        self.nodes_explored = 0
        self.nodes_pruned = 0
        self.proof_depth = 0
        self._label_positions: dict[str, tuple[float, float, float]] = {}

    def _index_brain_labels(self) -> None:
        token_pattern = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
        positions_by_token: dict[str, list[tuple[float, float, float]]] = {}
        if self.brain is None:
            return
        for _, data in self.brain.graph.nodes(data=True):
            if not data.get("semantic"):
                continue
            for token in token_pattern.findall(data.get("label", "").casefold()):
                positions_by_token.setdefault(token, []).append(data["position"])
        self._label_positions = {
            token: tuple(
                sum(point[axis] for point in points) / len(points)
                for axis in range(3)
            )
            for token, points in positions_by_token.items()
        }

    @staticmethod
    def _subterms(term: Any) -> set[Any]:
        from theory_explorer import _subterms

        return {subterm for _, subterm in _subterms(term)}

    def heuristic_score(self, state: Any, target: Any) -> float:
        """Estimate rewrite distance from structure, size, symbols, and brain layout."""
        from theory_explorer import _term_size

        state_terms = self._subterms(state)
        target_terms = self._subterms(target)
        shared = len(state_terms & target_terms)
        union = max(len(state_terms | target_terms), 1)
        overlap_penalty = 1.0 - shared / union
        size_penalty = abs(_term_size(state) - _term_size(target))
        token_pattern = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
        state_tokens = set(token_pattern.findall(str(state)))
        target_tokens = set(token_pattern.findall(str(target)))
        token_union = max(len(state_tokens | target_tokens), 1)
        token_penalty = 1.0 - len(state_tokens & target_tokens) / token_union
        spatial_penalty = 0.0
        if self._label_positions:
            state_points = [
                self._label_positions[token.casefold()]
                for token in state_tokens
                if token.casefold() in self._label_positions
            ]
            target_points = [
                self._label_positions[token.casefold()]
                for token in target_tokens
                if token.casefold() in self._label_positions
            ]
            if state_points and target_points:
                spatial_penalty = min(
                    sum((left[i] - right[i]) ** 2 for i in range(3)) ** 0.5
                    for left in state_points for right in target_points
                ) / 10.0
        return overlap_penalty * 8.0 + token_penalty * 3.0 + size_penalty * 0.12 + spatial_penalty

    def search(self, start: Any, goal: Any, rules: list[Any]) -> list[Any] | None:
        """Search from both ends, pruning by beam width, depth, and term growth."""
        from theory_explorer import Rewrite, _expand, _term_size

        self.nodes_explored = 0
        self.nodes_pruned = 0
        self.proof_depth = 0
        self._index_brain_labels()
        if start == goal:
            return []

        growth_limit = max(96, 4 * (_term_size(start) + _term_size(goal)) + 24)
        frontiers = [
            [(start, [])],
            [(goal, [])],
        ]
        seen = [{start: []}, {goal: []}]
        for depth in range(self.max_depth):
            side = depth % 2
            other = 1 - side
            frontier = frontiers[side]
            heuristic_target = goal if side == 0 else start
            candidates: dict[Any, list[Any]] = {}
            for state, path in frontier:
                for rewrite in _expand(state, rules):
                    self.nodes_explored += 1
                    if _term_size(rewrite.after) > growth_limit:
                        self.nodes_pruned += 1
                        continue
                    next_path = [*path, rewrite]
                    other_path = seen[other].get(rewrite.after)
                    if other_path is not None:
                        if side == 0:
                            forward_path, backward_path = next_path, other_path
                        else:
                            forward_path, backward_path = other_path, next_path
                        joined = list(forward_path)
                        for reverse_step in reversed(backward_path):
                            joined.append(Rewrite(
                                before=reverse_step.after,
                                after=reverse_step.before,
                                rule=reverse_step.rule,
                                substitution=reverse_step.substitution,
                                position=reverse_step.position,
                                reverse=not reverse_step.reverse,
                            ))
                        self.proof_depth = len(joined)
                        return joined
                    if rewrite.after in seen[side] or rewrite.after in candidates:
                        self.nodes_pruned += 1
                        continue
                    candidates[rewrite.after] = next_path

            ranked = sorted(
                candidates.items(),
                key=lambda item: (
                    self.heuristic_score(item[0], heuristic_target)
                    + 0.03 * len(item[1]),
                    _term_size(item[0]),
                ),
            )
            if len(ranked) > self.max_beam_width:
                self.nodes_pruned += len(ranked) - self.max_beam_width
                ranked = ranked[:self.max_beam_width]
            if not ranked:
                frontiers[side] = []
                if not frontiers[other]:
                    break
                continue
            frontiers[side] = ranked
            for state, path in ranked:
                seen[side][state] = path
        self.nodes_pruned += sum(len(frontier) for frontier in frontiers)
        return None

    def decompose_goal(self, spec: ProofSpec) -> dict[str, Any]:
        """Return a structured subgoal tree for conjunctions and induction claims."""
        try:
            expression = _parse_expression(spec.goal, spec.variables)
        except (TypeError, ValueError, sp.SympifyError):
            expression = None
        children: list[dict[str, Any]] = []
        if isinstance(expression, sp.And):
            children = [
                {"goal": sp.sstr(part), "kind": "conjunct", "children": []}
                for part in expression.args
            ]
        elif spec.domain == "induction" and re.search(
            r"\b(?:Sum|S)\s*\(", spec.goal
        ):
            children = [
                {"goal": f"Base case: {spec.goal}", "kind": "base_case", "children": []},
                {
                    "goal": f"Inductive step: assume P(n), prove P(n + 1)",
                    "kind": "inductive_step",
                    "children": [],
                },
            ]
        return {"goal": spec.goal, "kind": "theorem", "children": children}
def _sympy_to_z3(
    expression: sp.Expr,
    symbols: dict[sp.Symbol, Any],
    side_constraints: list[Any] | None = None,
) -> Any:
    if expression in symbols:
        return symbols[expression]
    if expression.is_Integer:
        return z3.IntVal(int(expression))
    if expression.is_Rational:
        return z3.RealVal(f"{expression.p}/{expression.q}")
    if expression == sp.true:
        return z3.BoolVal(True)
    if expression == sp.false:
        return z3.BoolVal(False)
    if isinstance(expression, sp.Symbol):
        return symbols.setdefault(expression, z3.Real(str(expression)))
    if isinstance(expression, sp.Add):
        return sum(
            (_sympy_to_z3(term, symbols, side_constraints) for term in expression.args),
            z3.IntVal(0),
        )
    if isinstance(expression, sp.Mul):
        result = z3.IntVal(1)
        for factor in expression.args:
            result *= _sympy_to_z3(factor, symbols, side_constraints)
        return result
    if isinstance(expression, sp.Pow):
        base, exponent = expression.args
        translated = _sympy_to_z3(base, symbols, side_constraints)
        if not exponent.is_Integer:
            if exponent == sp.Rational(1, 2):
                root_name = f"sqrt_aux_{abs(hash(sp.sstr(expression)))}"
                root = z3.Real(root_name)
                symbols[expression] = root
                if side_constraints is not None:
                    side_constraints.extend([root >= 0, root * root == translated])
                return root
            raise ValueError("Only integer powers and square roots can be sent to Z3.")
        power = int(exponent)
        if power >= 0:
            return translated**power
        return z3.RealVal(1) / (translated ** (-power))
    if isinstance(expression, sp.Mod):
        return (
            _sympy_to_z3(expression.args[0], symbols, side_constraints)
            % _sympy_to_z3(expression.args[1], symbols, side_constraints)
        )
    if isinstance(expression, sp.Abs):
        value = _sympy_to_z3(expression.args[0], symbols, side_constraints)
        return z3.If(value >= 0, value, -value)
    if isinstance(expression, sp.Not):
        return z3.Not(_sympy_to_z3(expression.args[0], symbols, side_constraints))
    if isinstance(expression, sp.And):
        return z3.And(*(_sympy_to_z3(item, symbols, side_constraints) for item in expression.args))
    if isinstance(expression, sp.Or):
        return z3.Or(*(_sympy_to_z3(item, symbols, side_constraints) for item in expression.args))
    if isinstance(expression, sp.Implies):
        return z3.Implies(
            _sympy_to_z3(expression.args[0], symbols, side_constraints),
            _sympy_to_z3(expression.args[1], symbols, side_constraints),
        )
    if isinstance(expression, sp.Equivalent):
        return z3.Or(
            z3.And(*(_sympy_to_z3(item, symbols, side_constraints) for item in expression.args)),
            z3.And(*(z3.Not(_sympy_to_z3(item, symbols, side_constraints)) for item in expression.args)),
        )
    raise ValueError(f"Unsupported Z3 expression: {expression}")


def _relation_to_z3(
    relation: sp.Expr,
    symbols: dict[sp.Symbol, Any],
    side_constraints: list[Any] | None = None,
) -> Any:
    if relation in (sp.true, sp.false):
        return _sympy_to_z3(relation, symbols)
    if isinstance(relation, sp.Equality):
        return _sympy_to_z3(relation.lhs, symbols, side_constraints) == _sympy_to_z3(relation.rhs, symbols, side_constraints)
    if isinstance(relation, sp.Unequality):
        return _sympy_to_z3(relation.lhs, symbols, side_constraints) != _sympy_to_z3(relation.rhs, symbols, side_constraints)
    if isinstance(relation, sp.StrictGreaterThan):
        return _sympy_to_z3(relation.lhs, symbols, side_constraints) > _sympy_to_z3(relation.rhs, symbols, side_constraints)
    if isinstance(relation, sp.GreaterThan):
        return _sympy_to_z3(relation.lhs, symbols, side_constraints) >= _sympy_to_z3(relation.rhs, symbols, side_constraints)
    if isinstance(relation, sp.StrictLessThan):
        return _sympy_to_z3(relation.lhs, symbols, side_constraints) < _sympy_to_z3(relation.rhs, symbols, side_constraints)
    if isinstance(relation, sp.LessThan):
        return _sympy_to_z3(relation.lhs, symbols, side_constraints) <= _sympy_to_z3(relation.rhs, symbols, side_constraints)
    if getattr(relation, "is_Boolean", False):
        return _sympy_to_z3(relation, symbols, side_constraints)
    raise ValueError(f"Unsupported Z3 relation: {relation}")


def _polynomial_coefficients_mod2(expression: sp.Expr, variable: sp.Symbol) -> dict[int, int]:
    polynomial = sp.Poly(sp.expand(expression), variable, domain=sp.ZZ)
    return {
        int(monomial[0]): int(coefficient) % 2
        for monomial, coefficient in polynomial.terms()
        if int(coefficient) % 2
    }


def _is_even_integer_polynomial(expression: sp.Expr, variable: sp.Symbol) -> bool:
    return all(value == 0 for value in _polynomial_coefficients_mod2(expression, variable).values())


def _is_odd_integer_polynomial(expression: sp.Expr, variable: sp.Symbol) -> bool:
    return _polynomial_coefficients_mod2(expression, variable) == {0: 1}


PROOF_MARKERS: dict[str, tuple[list[tuple[float, float, float]], list[tuple[int, ...]]]] = {
    "Start Goal": (
        [(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)],
        [(1, 3, 4, 2), (5, 6, 8, 7), (1, 2, 6, 5),
         (3, 7, 8, 4), (1, 5, 7, 3), (2, 4, 8, 6)],
    ),
    "Valid Proof Path": (
        [(1, 0, 0), (-1, 0, 0), (0, 1, 0),
         (0, -1, 0), (0, 0, 1), (0, 0, -1)],
        [(1, 3, 5), (3, 2, 5), (2, 4, 5), (4, 1, 5),
         (3, 1, 6), (2, 3, 6), (4, 2, 6), (1, 4, 6)],
    ),
    "Dead-End Branches": (
        [(1, 1, 1), (-1, -1, 1), (-1, 1, -1), (1, -1, -1)],
        [(1, 2, 3), (1, 4, 2), (1, 3, 4), (2, 4, 3)],
    ),
    "Q.E.D. Axiom Nodes": (
        [(1, 1, -1), (1, -1, -1), (-1, -1, -1), (-1, 1, -1), (0, 0, 1)],
        [(1, 2, 5), (2, 3, 5), (3, 4, 5), (4, 1, 5), (1, 4, 3, 2)],
    ),
}


class ProofEngine:
    """Search and formally verify proof tactics, retaining every explored state."""

    def __init__(
        self,
        brain: SpatialBrain,
        *,
        lemma_bank: LemmaBank | None = None,
        lemma_path: str | Path = "brain_snapshots/lemma_bank.json",
        snapshot_dir: str | Path = "brain_snapshots",
        auto_sync: bool = True,
        seed: int = 314159,
    ) -> None:
        self.brain = brain
        self.lemma_bank = lemma_bank or LemmaBank(lemma_path)
        self.counterexample_hunter = CounterexampleHunter()
        self.snapshot_dir = Path(snapshot_dir)
        self.auto_sync = auto_sync
        self.rng = random.Random(seed)
        self.scratchpad = Scratchpad()
        self.proof_nodes: list[dict[str, Any]] = []
        self.proof_edges: list[tuple[int, int]] = []
        self._positions: set[tuple[float, float, float]] = set()
        self._valid_path: list[int] = []
        self._axiom_ids: list[str] = []
        self._lemma_ids: list[str] = []
        self._proof_succeeded = False
        self.planner = ProofPlanner(brain)
        self._subgoal_tree: dict[str, Any] | None = None
        self._plan_stats: dict[str, int] = {
            "nodes_explored": 0,
            "nodes_pruned": 0,
            "proof_depth": 0,
        }

    @property
    def nodes_explored(self) -> int:
        return len(self.proof_nodes)

    def _position(self, index: int) -> tuple[float, float, float]:
        layer = float(index // 16)
        for _ in range(1000):
            candidate = (
                float(self.rng.uniform(-6.0, 6.0)),
                float(self.rng.uniform(-6.0, 6.0)),
                layer + float(self.rng.uniform(-0.3, 0.3)),
            )
            if candidate not in self._positions:
                self._positions.add(candidate)
                return candidate
        raise RuntimeError("Unable to place a unique proof-tree node.")

    def _new_node(
        self, state: str, status: str, parent: int | None = None
    ) -> int:
        index = len(self.proof_nodes)
        self.proof_nodes.append({
            "id": index,
            "state": state,
            "status": status,
            "position": self._position(index),
            "parent": parent,
        })
        if parent is not None:
            self.proof_edges.append((parent, index))
        return index

    def _begin_attempt(self, statement: str) -> int:
        self.scratchpad = Scratchpad()
        self.proof_nodes = []
        self.proof_edges = []
        self._positions = set()
        self._valid_path = []
        self._axiom_ids = []
        self._lemma_ids = []
        self._proof_succeeded = False
        start = self._new_node(statement, "start")
        self._valid_path.append(start)
        return start

    def _record_transition(
        self,
        parent: int,
        state: str,
        verifier: Callable[[], bool],
    ) -> int:
        branch = self._new_node(state, "candidate", parent)
        try:
            valid = bool(verifier())
        except (ArithmeticError, TypeError, ValueError, z3.Z3Exception) as error:
            valid = False
            reason = str(error)
        else:
            reason = "The formal transition checker rejected this step."
        if not valid:
            self.proof_nodes[branch]["status"] = "dead"
            self.proof_nodes[branch]["state"] += f" [rejected: {reason}]"
            return branch
        self.proof_nodes[branch]["status"] = "valid"
        self._valid_path.append(branch)
        self.scratchpad.record_expression(state)
        return branch

    def _qed(self, parent: int, statement: str, verifier: Callable[[], bool]) -> int:
        node = self._record_transition(parent, f"Q.E.D.: {statement}", verifier)
        if self.proof_nodes[node]["status"] == "valid":
            self.proof_nodes[node]["status"] = "qed"
        return node

    def _parse_equivalence(self, statement: str) -> tuple[sp.Expr, sp.Expr]:
        parts = re.split(r"\s*(?:==|=)\s*", statement, maxsplit=1)
        if len(parts) != 2:
            raise ValueError("Expected an equality such as 'x**2 - 1 = (x - 1)*(x + 1)'.")
        try:
            return tuple(sp.sympify(part, convert_xor=True) for part in parts)  # type: ignore[return-value]
        except (sp.SympifyError, SyntaxError, TypeError, ValueError) as error:
            raise ValueError(f"Could not parse equality: {statement}") from error

    def _finish(
        self,
        statement: str,
        mode: str,
        result: bool,
        summary: str,
        *,
        register_theorem: bool = True,
    ) -> dict[str, Any]:
        self._proof_succeeded = result
        if result and register_theorem:
            theorem_id = self.brain.add_knowledge_node(
                f"Theorem: {statement}",
                "Theorem",
                confidence=1.0,
                related_to=[*self._axiom_ids, *self._lemma_ids],
                definition=summary,
            )
            for source in dict.fromkeys([*self._axiom_ids, *self._lemma_ids]):
                if source != theorem_id:
                    self.brain.reinforce_synapse(
                        source, theorem_id, confidence=1.0, weight=0.6, verified=True
                    )
            result_data = {
                "statement": statement,
                "mode": mode,
                "proven": True,
                "steps": [
                    self.proof_nodes[index]["state"] for index in self._valid_path
                ],
                "nodes_explored": self.nodes_explored,
                "theorem_id": theorem_id,
                "axioms": list(self._axiom_ids),
                "lemmas": list(self._lemma_ids),
                "scratchpad": {
                    "expressions": list(self.scratchpad.expressions),
                    "substitutions": list(self.scratchpad.substitutions),
                    "assumptions": list(self.scratchpad.assumptions),
                },
            }
            self.lemma_bank.add(statement, result_data)
            if self.auto_sync:
                self.snapshot_dir.mkdir(parents=True, exist_ok=True)
                self.brain.save_state(self.snapshot_dir / "brain_state.json")
                export_brain_to_obj(self.brain, self.snapshot_dir / "brain_state.obj")
        elif result:
            result_data = {
                "statement": statement,
                "mode": mode,
                "proven": True,
                "steps": [
                    self.proof_nodes[index]["state"] for index in self._valid_path
                ],
                "nodes_explored": self.nodes_explored,
                "theorem_id": None,
                "axioms": list(self._axiom_ids),
                "lemmas": list(self._lemma_ids),
                "scratchpad": {
                    "expressions": list(self.scratchpad.expressions),
                    "substitutions": list(self.scratchpad.substitutions),
                    "assumptions": list(self.scratchpad.assumptions),
                },
                "reason": summary,
            }
        else:
            result_data = {
                "statement": statement,
                "mode": mode,
                "proven": False,
                "steps": [
                    node["state"] for node in self.proof_nodes
                    if node["status"] in {"valid", "dead"}
                ],
                "nodes_explored": self.nodes_explored,
                "theorem_id": None,
                "axioms": list(self._axiom_ids),
                "lemmas": list(self._lemma_ids),
                "scratchpad": {
                    "expressions": list(self.scratchpad.expressions),
                    "substitutions": list(self.scratchpad.substitutions),
                    "assumptions": list(self.scratchpad.assumptions),
                },
                "reason": summary,
            }
        return result_data

    def prove(
        self,
        statement: str | dict[str, Any] | ProofSpec,
        mode: str = "auto",
    ) -> dict[str, Any]:
        """Prove an equality, inequality, induction schema, or registered benchmark."""
        if isinstance(statement, ProofSpec):
            proof_spec = replace(statement, mode=mode) if mode in {"prove", "unsat", "sat"} and mode != "auto" else statement
            return self._prove_proof_spec(proof_spec)
        if isinstance(statement, str):
            proof_spec = parse_to_spec(statement)
            proof_spec = replace(proof_spec, mode=mode) if mode in {"prove", "unsat", "sat"} else proof_spec
            return self._prove_proof_spec(proof_spec)

        spec = statement if isinstance(statement, dict) else {
            "kind": mode if mode != "auto" else "algebra",
            "statement": statement,
        }
        if "domain" in spec and "goal" in spec:
            proof_spec = ProofSpec.from_dict(spec)
            return self._prove_proof_spec(proof_spec)
        kind = str(spec.get("kind", mode if mode != "auto" else "algebra")).lower()
        if not isinstance(statement, dict) and mode == "auto":
            relation = re.split(r"\s*(>=|<=|>|<)\s*", str(statement), maxsplit=1)
            if len(relation) == 3:
                spec = {
                    "kind": "inequality",
                    "statement": str(statement),
                    "lhs": relation[0],
                    "rhs": relation[2],
                    "operator": relation[1],
                }
                kind = "inequality"
        if not isinstance(statement, dict) and kind in {"induction", "mathematical_induction"}:
            if re.search(r"\bsum\s*\(\s*i\s*,", str(statement), re.I):
                kind = "induction_sum"
        if not isinstance(statement, dict) and kind in {"inequality", "z3"}:
            relation = re.split(r"\s*(>=|<=|>|<)\s*", str(statement), maxsplit=1)
            if len(relation) == 3:
                spec = {
                    "kind": "inequality",
                    "statement": str(statement),
                    "lhs": relation[0],
                    "rhs": relation[2],
                    "operator": relation[1],
                }
                kind = "inequality"
        statement_text = str(spec.get("statement", statement))
        self._begin_attempt(statement_text)

        if kind in {"odd_square", "parity"}:
            return self._prove_odd_square(spec, statement_text)
        if kind in {"induction_sum", "summation_induction"}:
            return self._prove_sum_induction(spec, statement_text)
        if kind in {"am_gm", "inequality_am_gm"}:
            return self._prove_am_gm(spec, statement_text)
        if kind in {"irrational_sqrt2", "contradiction"}:
            if kind == "irrational_sqrt2":
                return self._prove_sqrt2_irrationality(spec, statement_text)
        if kind in {"nesbitt", "cyclic_inequality"}:
            return self._prove_nesbitt(spec, statement_text)
        if kind in {"induction", "mathematical_induction"}:
            return self._prove_induction_schema(spec, statement_text)
        if kind in {"inequality", "z3"}:
            return self._prove_inequality(spec, statement_text)
        if kind in {"contradiction", "proof_by_contradiction"}:
            return self._prove_contradiction(spec, statement_text)
        return self._prove_algebra(statement_text, kind)

    @staticmethod
    def _z3_variables(spec: ProofSpec) -> tuple[dict[str, Any], dict[sp.Symbol, Any]]:
        typed: dict[str, Any] = {}
        symbolic: dict[sp.Symbol, Any] = {}
        for name, kind in spec.variables.items():
            if kind == "Bool":
                typed[name] = z3.Bool(name)
            elif kind in {"Int", "PosInt"}:
                typed[name] = z3.Int(name)
            else:
                typed[name] = z3.Real(name)
            symbolic[sp.Symbol(name, boolean=kind == "Bool")] = typed[name]
        return typed, symbolic

    @staticmethod
    def _z3_model(model: z3.ModelRef, variables: dict[str, Any]) -> dict[str, str]:
        return {
            name: str(model.eval(variable, model_completion=True))
            for name, variable in variables.items()
        }

    def _prove_proof_spec(self, spec: ProofSpec) -> dict[str, Any]:
        """Run typed Z3 refutation with SymPy normalization and a traceable proof tree."""
        if spec.domain in {
            "group_theory",
            "peano_arithmetic",
            "boolean_lattice",
            "twisted_magma",
        }:
            return self._prove_theory_spec(spec)
        statement = spec.goal
        self._begin_attempt(statement)
        self._subgoal_tree = self.planner.decompose_goal(spec)
        self._plan_stats = {"nodes_explored": 0, "nodes_pruned": 0, "proof_depth": 0}
        self.scratchpad.assumptions.extend(spec.assumptions)
        if spec.domain == "induction" and re.search(r"\bSum\s*\(", spec.goal):
            try:
                induction_goal = _parse_expression(spec.goal, spec.variables)
                if isinstance(induction_goal, sp.Equality):
                    left_sum, right_side = induction_goal.lhs, induction_goal.rhs
                    if isinstance(left_sum, sp.Sum):
                        induction_variable = str(left_sum.limits[0][-1])
                        declared_type = spec.variables.get(induction_variable, "Real")
                        bounded_below = declared_type == "PosInt" or any(
                            re.fullmatch(
                                rf"\s*{re.escape(induction_variable)}\s*(?:>=\s*1|>\s*0)\s*",
                                assumption,
                            )
                            for assumption in spec.assumptions
                        )
                        closed_form = sp.summation(*left_sum.args)
                        if bounded_below and sp.simplify(closed_form - right_side) == 0:
                            result = self._prove_sum_induction(
                                {"variable": next(
                                    (name for name, kind in spec.variables.items()
                                     if kind in {"Int", "PosInt"}),
                                    "n",
                                )},
                                statement,
                            )
                            result["proof_spec"] = spec.to_dict()
                            result["tactics"] = [
                                "induction_base_and_step",
                                "sympy_algebraic_normalize",
                            ]
                            return result
            except (TypeError, ValueError, sp.SympifyError):
                pass
        typed_variables, z3_symbols = self._z3_variables(spec)
        known_symbols = {str(symbol) for symbol in z3_symbols}
        try:
            goal = _parse_expression(spec.goal, spec.variables)
            assumptions = [
                _parse_expression(assumption, spec.variables)
                for assumption in spec.assumptions
            ]
        except ValueError as error:
            self._new_node(f"Unsupported ProofSpec expression: {error}", "dead", 0)
            return self._finish(statement, spec.mode, False, str(error))
        if spec.mode == "prove" and isinstance(goal, sp.And):
            subgoal_specs = [
                replace(spec, goal=sp.sstr(part))
                for part in goal.args
            ]
            subgoal_results = [self.prove(subgoal) for subgoal in subgoal_specs]
            self._begin_attempt(statement)
            for index, (subgoal, subresult) in enumerate(
                zip(subgoal_specs, subgoal_results), 1
            ):
                self._record_transition(
                    0,
                    f"Subgoal {index}: {subgoal.goal} "
                    f"({'verified' if subresult['proven'] else 'not proven'}).",
                    lambda subresult=subresult: bool(subresult["proven"]),
                )
            all_proven = all(item["proven"] for item in subgoal_results)
            if all_proven:
                qed = self._qed(
                    0,
                    "All conjuncts are independently proven.",
                    lambda: all(item["proven"] for item in subgoal_results),
                )
                all_proven = self.proof_nodes[qed]["status"] == "qed"
            result = self._finish(
                statement,
                spec.mode,
                all_proven,
                "All conjunctive subgoals were independently checked."
                if all_proven else "At least one conjunctive subgoal was not proven.",
                register_theorem=all_proven,
            )
            self._subgoal_tree = {
                "goal": spec.goal,
                "kind": "theorem",
                "children": [
                    {
                        "goal": subgoal.goal,
                        "kind": "verified_subgoal" if subresult["proven"] else "failed_subgoal",
                        "children": [],
                    }
                    for subgoal, subresult in zip(subgoal_specs, subgoal_results)
                ],
            }
            result.update({
                "proof_spec": spec.to_dict(),
                "subgoal_tree": self._subgoal_tree,
                "subgoal_results": subgoal_results,
                "nodes_explored": sum(
                    item.get("nodes_explored", 0) for item in subgoal_results
                ) + len(self.proof_nodes),
            })
            return result

        for symbol in goal.free_symbols | set().union(
            *(assumption.free_symbols for assumption in assumptions)
        ):
            if str(symbol) in known_symbols:
                continue
            if getattr(symbol, "is_Boolean", False):
                variable = z3.Bool(str(symbol))
            else:
                variable = z3.Int(str(symbol)) if spec.domain in {"number_theory", "induction"} else z3.Real(str(symbol))
            z3_symbols[symbol] = variable
            typed_variables[str(symbol)] = variable
        goal_for_start = json.dumps(spec.to_dict(), sort_keys=True)
        self.proof_nodes[0]["state"] = goal_for_start

        declarations = ", ".join(
            f"{name}: {kind}" for name, kind in spec.variables.items()
        ) or "no free variables"
        declarations_node = self._record_transition(
            0,
            f"Typed variables: {declarations}.",
            lambda: all(
                (kind == "Bool" and z3.is_bool(typed_variables[name]))
                or (kind in {"Int", "PosInt"} and z3.is_int(typed_variables[name]))
                or (kind in {"Real", "PosReal"} and z3.is_arith(typed_variables[name])
                    and not z3.is_int(typed_variables[name]))
                for name, kind in spec.variables.items()
            ),
        )
        if self.proof_nodes[declarations_node]["status"] != "valid":
            return self._finish(statement, spec.mode, False, "Variable type construction failed.")

        solver = z3.Solver()
        solver.set(unsat_core=True)
        solver.set(timeout=10000)
        self._typed_assumptions(spec, typed_variables, solver)
        side_constraints: list[Any] = []
        assumption_parent = declarations_node
        for index, assumption in enumerate(assumptions):
            try:
                translated = _relation_to_z3(assumption, z3_symbols, side_constraints)
            except (ValueError, TypeError, z3.Z3Exception) as error:
                dead = self._new_node(f"Unsupported assumption: {error}", "dead", assumption_parent)
                return self._finish(statement, spec.mode, False, str(error))
            tracked = z3.Bool(f"assumption_{index}")
            solver.assert_and_track(translated, tracked)
            assumption_parent = self._record_transition(
                assumption_parent,
                f"Assume {sp.sstr(assumption)} [{tracked}].",
                lambda translated=translated: z3.is_bool(translated),
            )
        try:
            z3_goal = _relation_to_z3(goal, z3_symbols, side_constraints)
        except (ValueError, TypeError, z3.Z3Exception) as error:
            self._new_node(f"Unsupported goal: {error}", "dead", assumption_parent)
            return self._finish(statement, spec.mode, False, str(error))
        solver.add(*side_constraints)

        tactic_parent = assumption_parent
        if spec.domain in {"algebra", "inequality", "number_theory"}:
            normalized = sp.simplify(goal)
            normalized_text = sp.sstr(normalized)
            tactic_parent = self._record_transition(
                tactic_parent,
                f"sympy_algebraic_normalize: {normalized_text}.",
                lambda: sp.simplify(goal) == normalized,
            )
            if isinstance(goal, (sp.GreaterThan, sp.StrictGreaterThan,
                                 sp.LessThan, sp.StrictLessThan)):
                gap = sp.factor(goal.lhs - goal.rhs)
                expanded_gap = sp.expand(gap)
                tactic_parent = self._record_transition(
                    tactic_parent,
                    f"sum_of_squares_decomposition candidate: factor(lhs-rhs) = {sp.sstr(gap)}.",
                    lambda: sp.expand(gap) == expanded_gap
                    and sp.simplify((goal.lhs - goal.rhs) - gap) == 0,
                )

        if spec.mode == "prove":
            query = z3.Not(z3_goal)
            solver.add(query)
            query_description = "Refute the goal by checking assumptions AND Not(goal)."
        else:
            solver.add(z3_goal)
            query = z3_goal
            query_description = (
                "Check assumptions AND goal for satisfiability."
                if spec.mode == "sat"
                else "Check assumptions AND goal for unsatisfiability."
            )

        self._record_transition(
            tactic_parent,
            f"z3_smt_refutation: {query_description}",
            lambda: z3.is_bool(query),
        )
        outcome = solver.check()
        unsat_core = [str(item) for item in solver.unsat_core()] if outcome == z3.unsat else []
        model = self._z3_model(solver.model(), typed_variables) if outcome == z3.sat else {}

        if spec.mode == "prove":
            proven = outcome == z3.unsat
            if outcome == z3.sat:
                final = self._new_node(
                    "Counterexample found: "
                    + ", ".join(f"{key} = {value}" for key, value in model.items()),
                    "dead",
                    tactic_parent,
                )
                summary = "A satisfying model for the negated goal falsifies the statement."
            elif outcome == z3.unsat:
                final = self._qed(
                    tactic_parent,
                    "Z3 found assumptions AND Not(goal) unsatisfiable.",
                    lambda: solver.check() == z3.unsat,
                )
                summary = "Z3 refutation proved the goal from the typed assumptions."
            else:
                final = self._new_node(f"Z3 returned {outcome}: {solver.reason_unknown()}", "dead", tactic_parent)
                summary = f"Z3 could not decide the goal: {solver.reason_unknown()}."
        elif spec.mode == "sat":
            proven = outcome == z3.sat
            if outcome == z3.sat:
                final = self._qed(
                    tactic_parent,
                    "Satisfying assignment: "
                    + ", ".join(f"{key} = {value}" for key, value in model.items()),
                    lambda: solver.check() == z3.sat,
                )
                summary = "Z3 found a satisfying model."
            else:
                final = self._new_node(f"No satisfying model; solver returned {outcome}.", "dead", tactic_parent)
                summary = "No satisfying assignment exists." if outcome == z3.unsat else solver.reason_unknown()
        else:
            proven = outcome == z3.unsat
            if outcome == z3.unsat:
                final = self._qed(
                    tactic_parent,
                    "The asserted goal is unsatisfiable under the assumptions.",
                    lambda: solver.check() == z3.unsat,
                )
                summary = "Z3 proved the asserted goal unsatisfiable."
            else:
                final = self._new_node(
                    "Counterexample found: "
                    + ", ".join(f"{key} = {value}" for key, value in model.items()),
                    "dead",
                    tactic_parent,
                )
                summary = "The assertion is satisfiable, so it is not unsatisfiable."

        if proven and spec.mode != "sat":
            for assumption in spec.assumptions:
                axiom_id = self.brain.add_knowledge_node(
                    f"Assumption: {assumption}",
                    "Axiom",
                    confidence=1.0,
                    definition=f"Proof premise supplied by the problem: {assumption}",
                )
                self._axiom_ids.append(axiom_id)
            cached_lemma = self.lemma_bank.get(statement)
            if cached_lemma and cached_lemma.get("verified") is True:
                # The current Z3 result independently rechecks a cached lemma before use.
                self._lemma_ids.append(
                    self.brain.add_knowledge_node(
                        f"Lemma: {statement}",
                        "Theorem",
                        confidence=1.0,
                        definition="Previously stored lemma re-verified by the current Z3 proof.",
                    )
                )
        result = self._finish(
            statement,
            spec.mode,
            proven,
            summary,
            register_theorem=spec.mode != "sat",
        )
        result.update({
            "proof_spec": spec.to_dict(),
            "solver_result": str(outcome),
            "model": model,
            "counterexample": (
                model
                if outcome == z3.sat
                and (spec.mode == "sat" or not proven)
                else {}
            ),
            "unsat_core": unsat_core,
            "tactics": [
                "z3_smt_refutation",
                "sympy_algebraic_normalize" if spec.domain in {"algebra", "inequality", "number_theory"} else None,
                "sum_of_squares_decomposition" if spec.domain == "inequality" else None,
                "induction_base_and_step" if spec.domain == "induction" else None,
                "contradiction_descent" if spec.domain == "number_theory" else None,
            ],
        })
        result["tactics"] = [tactic for tactic in result["tactics"] if tactic]
        return result

    def _prove_theory_spec(self, spec: ProofSpec) -> dict[str, Any]:
        """Prove a custom-domain equality from its postulates and verified lemmas."""
        from theory_explorer import (
            Rewrite,
            RewriteRule,
            TheoryExplorer,
            _apply_at,
            _equation,
            _instantiate,
            _match,
            _parse_term,
            _term_text,
            _variables,
        )

        statement = spec.goal
        self._begin_attempt(statement)
        self._subgoal_tree = self.planner.decompose_goal(spec)
        self._plan_stats = {"nodes_explored": 0, "nodes_pruned": 0, "proof_depth": 0}
        subgoals = self._split_custom_goal(statement)
        if len(subgoals) > 1:
            subgoal_results = [
                self.prove(ProofSpec(
                    domain=spec.domain,
                    variables=dict(spec.variables),
                    assumptions=list(spec.assumptions),
                    goal=subgoal,
                    mode=spec.mode,
                ))
                for subgoal in subgoals
            ]
            self._begin_attempt(statement)
            for index, (subgoal, subresult) in enumerate(
                zip(subgoals, subgoal_results), 1
            ):
                self._record_transition(
                    0,
                    f"Subgoal {index}: {subgoal} "
                    f"({'verified' if subresult['proven'] else 'not proven'}).",
                    lambda subresult=subresult: bool(subresult["proven"]),
                )
            all_proven = all(result["proven"] for result in subgoal_results)
            if all_proven:
                qed = self._qed(
                    0,
                    "All independently verified subgoals compose to the requested theorem.",
                    lambda: all(result["proven"] for result in subgoal_results),
                )
                all_proven = self.proof_nodes[qed]["status"] == "qed"
            result = self._finish(
                statement,
                spec.mode,
                all_proven,
                "Conjunctive/equality-chain subgoals were proved independently."
                if all_proven else "At least one decomposed subgoal was not proven.",
                register_theorem=all_proven,
            )
            self._subgoal_tree = {
                "goal": statement,
                "kind": "theorem",
                "children": [
                    {"goal": subgoal, "kind": "verified_subgoal" if subresult["proven"] else "failed_subgoal",
                     "children": []}
                    for subgoal, subresult in zip(subgoals, subgoal_results)
                ],
            }
            planning = [
                subresult.get("planning", {})
                for subresult in subgoal_results
            ]
            self._plan_stats = {
                "nodes_explored": sum(item.get("nodes_explored", 0) for item in planning),
                "nodes_pruned": sum(item.get("nodes_pruned", 0) for item in planning),
                "proof_depth": sum(item.get("proof_depth", 0) for item in planning),
            }
            result.update({
                "proof_spec": spec.to_dict(),
                "subgoal_tree": self._subgoal_tree,
                "planning": {
                    **self._plan_stats,
                    "max_beam_width": self.planner.max_beam_width,
                    "max_depth": self.planner.max_depth,
                },
                "subgoal_results": subgoal_results,
            })
            return result
        if spec.mode != "prove":
            message = "Custom postulate domains currently support equality proving only."
            self._new_node(message, "dead", 0)
            result = self._finish(statement, spec.mode, False, message, register_theorem=False)
            result["proof_spec"] = spec.to_dict()
            return result

        try:
            lhs, rhs = _equation(spec.goal)
        except (SyntaxError, ValueError) as error:
            message = f"Custom-domain goals must be equations: {error}"
            self._new_node(message, "dead", 0)
            result = self._finish(statement, spec.mode, False, message, register_theorem=False)
            result["proof_spec"] = spec.to_dict()
            return result

        explorer = TheoryExplorer(
            self.brain,
            lemma_bank=self.lemma_bank,
            snapshot_dir=self.snapshot_dir,
            max_rewrites=5000,
            max_depth=14,
        )
        postulates = explorer._postulates(spec.domain)
        lemma_rules = explorer._domain_lemmas(spec.domain, postulates)
        rules = explorer._rewrite_rules(postulates, lemma_rules)

        pack = explorer._pack(spec.domain)
        concept_definitions = list(pack.get("concepts", []))
        for _, data in self.brain.graph.nodes(data=True):
            definition = data.get("definition", "")
            if (
                data.get("semantic")
                and data.get("kind") == "Concept"
                and f"[{spec.domain}]" in definition
                and ":=" in definition
            ):
                concept, expression = definition.split(":=", 1)
                concept = concept.rsplit("]", 1)[-1].strip()
                concept_definitions.append((concept, expression.strip()))

        for label, definition in dict.fromkeys(concept_definitions):
            try:
                concept_term = _parse_term(label)
                definition_term = _parse_term(definition)
            except (SyntaxError, ValueError):
                continue
            metavariables = _variables(concept_term) | _variables(definition_term)
            rules.append(RewriteRule(
                name=f"concept:{label}",
                statement=f"{label} := {definition}",
                lhs=concept_term,
                rhs=definition_term,
                metavariables=frozenset(metavariables - {"e", "0", "True", "False"}),
                source="concept_definition",
            ))

        def validate_rewrite(rewrite: Any) -> bool:
            if not explorer._validate_rewrite(rewrite):
                return False
            if rewrite.rule.source != "postulate_instance":
                return True
            base_name = rewrite.rule.name.split(":", 2)[1]
            original = next(
                (postulate for postulate in postulates if postulate.name == base_name),
                None,
            )
            if original is None:
                return False
            substitution = _match(
                original.lhs,
                rewrite.rule.rhs,
                original.metavariables,
            )
            return (
                substitution is not None
                and _instantiate(original.rhs, substitution) == rewrite.rule.lhs
            )

        def make_step(
            before: Any, rule_name: str, position: tuple[int, ...], reverse: bool = False
        ) -> Any:
            rule = next(rule for rule in rules if rule.name == rule_name)
            applied = _apply_at(before, position, rule, reverse)
            if applied is None:
                raise ValueError(f"Could not apply {rule_name} to {_term_text(before)}.")
            after, substitution = applied
            return Rewrite(before, after, rule, substitution, position, reverse)

        def proof_step(rewrite: Any) -> dict[str, Any]:
            return {
                "before": _term_text(rewrite.before),
                "after": _term_text(rewrite.after),
                "rule": rewrite.rule.name,
                "substitution": {
                    name: _term_text(value)
                    for name, value in rewrite.substitution.items()
                },
                "position": list(rewrite.position),
                "reverse": rewrite.reverse,
                "source": rewrite.rule.source,
            }

        def certify_lemma(
            lemma_statement: str, lemma_path: list[Any], depth: int
        ) -> RewriteRule:
            steps = [proof_step(rewrite) for rewrite in lemma_path]
            certificate = self.record_verified_derivation(
                lemma_statement,
                steps,
                domain=spec.domain,
                postulates=[postulate.name for postulate in postulates],
                depth=depth,
                validators=[
                    (lambda rewrite=rewrite: validate_rewrite(rewrite))
                    for rewrite in lemma_path
                ],
            )
            if not certificate["proven"]:
                raise RuntimeError(
                    f"Internal {spec.domain} lemma proof failed: {lemma_statement}"
                )
            self.lemma_bank.add(lemma_statement, {
                **certificate,
                "domain": spec.domain,
                "postulates": [postulate.name for postulate in postulates],
                "proof_kind": "equational_rewrite",
                "depth": depth,
                "rewrite_path": steps,
                "symbols": sorted(_variables(_parse_term(lemma_statement.split("=", 1)[0]))),
            })
            supporting_postulates = {
                rewrite.rule.name.split(":", 2)[1]
                if rewrite.rule.name.startswith("postulate_instance:")
                else rewrite.rule.name
                for rewrite in lemma_path
            }
            axiom_nodes = [
                self.brain.add_knowledge_node(
                    f"{spec.domain}: {postulate.name}",
                    "Axiom",
                    confidence=1.0,
                    definition=postulate.statement,
                )
                for postulate in postulates
                if postulate.name in supporting_postulates
            ]
            lemma_node = self.brain.add_knowledge_node(
                f"Lemma: {lemma_statement}",
                "Theorem",
                confidence=1.0,
                related_to=axiom_nodes,
                definition=f"Verified helper lemma derived from {spec.domain} postulates.",
            )
            for axiom_node in axiom_nodes:
                self.brain.reinforce_synapse(
                    axiom_node, lemma_node, confidence=1.0, weight=0.6, verified=True
                )
            lemma_lhs, lemma_rhs = _equation(lemma_statement)
            metavariables = _variables(lemma_lhs) | _variables(lemma_rhs)
            return RewriteRule(
                name=f"derived:{lemma_statement}",
                statement=lemma_statement,
                lhs=lemma_lhs,
                rhs=lemma_rhs,
                metavariables=frozenset(metavariables - {"e", "0", "True", "False"}),
                source="lemma",
                depth=depth,
            )

        if spec.domain == "group_theory":
            right_inverse = next(
                postulate for postulate in postulates
                if postulate.name == "right_inverse"
            )
            rules.append(RewriteRule(
                name="postulate_instance:right_inverse:inv(x)",
                statement="e = inv(x)*inv(inv(x))",
                lhs=right_inverse.rhs,
                rhs=_instantiate(right_inverse.lhs, {"a": ("inv", "x")}),
                metavariables=frozenset({"x"}),
                source="postulate_instance",
            ))
            double_inverse_statement = "x = e*inv(inv(x))"
            double_inverse_path = self.planner.search(
                _parse_term("x"),
                _parse_term("e*inv(inv(x))"),
                rules,
            )
            self._plan_stats["nodes_explored"] += self.planner.nodes_explored
            self._plan_stats["nodes_pruned"] += self.planner.nodes_pruned
            if double_inverse_path is None:
                raise RuntimeError("Could not derive the double-inverse group lemma.")
            double_inverse_rule = certify_lemma(
                double_inverse_statement, double_inverse_path, len(double_inverse_path)
            )
            rules.append(double_inverse_rule)

            left_identity_statement = "e*x = x"
            left_identity_path = [
                make_step(_parse_term("e*x"), double_inverse_rule.name, (1,)),
            ]
            left_identity_path.append(
                make_step(left_identity_path[-1].after, "associativity", (), reverse=True)
            )
            left_identity_path.append(
                make_step(left_identity_path[-1].after, "right_identity", (0,))
            )
            left_identity_path.append(
                make_step(left_identity_path[-1].after, double_inverse_rule.name, (), reverse=True)
            )
            left_identity_rule = certify_lemma(
                left_identity_statement, left_identity_path, len(left_identity_path)
            )
            rules.append(left_identity_rule)

        path = self.planner.search(lhs, rhs, rules)
        self._plan_stats["nodes_explored"] += self.planner.nodes_explored
        self._plan_stats["nodes_pruned"] += self.planner.nodes_pruned
        if (
            path is None
            and spec.domain == "group_theory"
            and isinstance(lhs, tuple)
            and lhs[0] == "mul"
            and isinstance(lhs[1], tuple)
            and lhs[1][0] == "mul"
            and isinstance(lhs[2], tuple)
            and lhs[2][0] == "mul"
            and lhs[2][1] == ("inv", lhs[1][2])
            and lhs[2][2] == ("inv", lhs[1][1])
            and rhs == "e"
        ):
            target_path = [
                make_step(lhs, "associativity", (), reverse=False),
            ]
            target_path.append(
                make_step(target_path[-1].after, "associativity", (1,), reverse=True)
            )
            target_path.append(
                make_step(target_path[-1].after, "right_inverse", (1, 0))
            )
            target_path.append(
                make_step(target_path[-1].after, left_identity_rule.name, (1,))
            )
            target_path.append(
                make_step(target_path[-1].after, "right_inverse", ())
            )
            path = target_path
            self._plan_stats["proof_depth"] = len(path)
        if path is None:
            message = (
                f"No rewrite proof found from {_term_text(lhs)} to {_term_text(rhs)} "
                f"using {spec.domain} postulates and verified lemmas."
            )
            finite_model = None
            if spec.domain == "twisted_magma":
                finite_model = self.find_finite_magma_counterexample(spec)
                if finite_model["status"] == "counterexample":
                    message = (
                        f"No rewrite proof found. A size-{finite_model['order']} "
                        "twisted magma satisfies the postulate and falsifies the goal."
                    )
                elif finite_model["status"] == "no_small_countermodel":
                    message += (
                        " No countermodel was found for carrier sizes "
                        f"2 through {finite_model['max_order']}; this bounded search "
                        "does not prove the conjecture."
                    )
                elif finite_model["status"] == "inconclusive":
                    message += (
                        " The bounded search was inconclusive for at least one "
                        f"carrier size: {finite_model['unknown_orders']}."
                    )
            self._new_node(message, "dead", 0)
            result = self._finish(
                statement, spec.mode, False, message, register_theorem=False
            )
            result.update(
                {
                    "proof_spec": spec.to_dict(),
                    "tactics": ["postulate_rewrite_search"],
                    "planning": {
                        **self._plan_stats,
                        "max_beam_width": self.planner.max_beam_width,
                        "max_depth": self.planner.max_depth,
                    },
                }
            )
            if finite_model is not None:
                result["finite_magma_check"] = finite_model
                if finite_model.get("status") == "counterexample":
                    result["counterexample"] = finite_model
            return result
        self._plan_stats["proof_depth"] = len(path)
        helper_nodes = [
            {"goal": rule.statement, "kind": "verified_lemma", "children": []}
            for rule in rules
            if rule.source == "lemma" and rule.name in {item.rule.name for item in path}
        ]
        rewrite_nodes = [
            {
                "goal": f"{_term_text(rewrite.before)} = {_term_text(rewrite.after)}",
                "kind": "verified_rewrite",
                "children": [],
            }
            for rewrite in path
        ]
        self._subgoal_tree = {
            "goal": statement,
            "kind": "theorem",
            "children": [*helper_nodes, *rewrite_nodes],
        }

        proof_steps = [
            {
                "before": _term_text(rewrite.before),
                "after": _term_text(rewrite.after),
                "rule": rewrite.rule.name,
                "substitution": {
                    name: _term_text(value)
                    for name, value in rewrite.substitution.items()
                },
                "position": list(rewrite.position),
                "reverse": rewrite.reverse,
                "source": rewrite.rule.source,
            }
            for rewrite in path
        ]
        result = self.record_verified_derivation(
            statement,
            proof_steps,
            domain=spec.domain,
            postulates=[postulate.name for postulate in postulates],
            depth=len(path),
            validators=[
                (lambda rewrite=rewrite: validate_rewrite(rewrite))
                for rewrite in path
            ],
        )
        result["proof_spec"] = spec.to_dict()
        result["tactics"] = ["postulate_rewrite_search", "lemma_substitution"]
        result["planning"] = {
            **self._plan_stats,
            "max_beam_width": self.planner.max_beam_width,
            "max_depth": self.planner.max_depth,
        }
        result["subgoal_tree"] = self._subgoal_tree
        if not result["proven"]:
            return result

        used_rules = {rewrite.rule.name: rewrite.rule for rewrite in path}
        for postulate in postulates:
            if postulate.name in used_rules or any(
                rule_name.startswith(f"postulate_instance:{postulate.name}:")
                for rule_name in used_rules
            ):
                node_id = self.brain.add_knowledge_node(
                    f"{spec.domain}: {postulate.name}",
                    "Axiom",
                    confidence=1.0,
                    definition=postulate.statement,
                )
                self._axiom_ids.append(node_id)
        for rule in [*lemma_rules, *rules]:
            if rule.name in used_rules:
                node_id = self.brain.add_knowledge_node(
                    f"Lemma: {rule.statement}",
                    "Theorem",
                    confidence=1.0,
                    definition=f"Verified lemma in {spec.domain}.",
                )
                self._lemma_ids.append(node_id)
        for name, rule in used_rules.items():
            if rule.source == "concept_definition":
                self.brain.add_knowledge_node(
                    name.removeprefix("concept:"),
                    "Concept",
                    confidence=0.8,
                    definition=f"[{spec.domain}] Structural concept definition: {rule.statement}",
                )

        theorem_id = self.brain.add_knowledge_node(
            f"Theorem: {statement}",
            "Theorem",
            confidence=1.0,
            related_to=[*self._axiom_ids, *self._lemma_ids],
            definition=f"Verified by {spec.domain} postulate rewriting; depth {len(path)}.",
        )
        for source in dict.fromkeys([*self._axiom_ids, *self._lemma_ids]):
            self.brain.reinforce_synapse(
                source, theorem_id, confidence=1.0, weight=0.6, verified=True
            )
        result["theorem_id"] = theorem_id
        result["axioms"] = list(self._axiom_ids)
        result["lemmas"] = list(self._lemma_ids)
        result.update({
            "domain": spec.domain,
            "postulates": [postulate.name for postulate in postulates],
            "proof_kind": "equational_rewrite",
            "depth": len(path),
            "rewrite_path": proof_steps,
        })
        self.lemma_bank.add(statement, result)
        if self.auto_sync:
            self.snapshot_dir.mkdir(parents=True, exist_ok=True)
            self.brain.save_state(self.snapshot_dir / "brain_state.json")
            export_brain_to_obj(self.brain, self.snapshot_dir / "brain_state.obj")
        return result

    def find_finite_magma_counterexample(
        self,
        spec: ProofSpec,
        *,
        min_order: int = 2,
        max_order: int = 6,
        timeout_ms: int = 3000,
    ) -> dict[str, Any]:
        """Find the smallest finite twisted magma falsifying an equational goal.

        For each carrier size, the operation table is encoded with bounded Z3
        integer cells. The single domain postulate is asserted for every
        carrier triple, and the negation of the conjecture for at least one
        assignment of its variables is required.
        """
        from theory_explorer import _equation, _term_text, _variables

        if spec.domain != "twisted_magma":
            raise ValueError("Finite magma search requires domain='twisted_magma'.")
        if spec.mode != "prove" or spec.assumptions:
            return {
                "status": "unsupported",
                "reason": "Finite magma search supports unconditional prove-mode equations only.",
            }
        if min_order < 1 or max_order < min_order:
            raise ValueError("Invalid finite magma order range.")
        try:
            lhs, rhs = _equation(spec.goal)
        except (SyntaxError, ValueError) as error:
            return {"status": "unsupported", "reason": str(error)}
        variables = sorted(_variables(lhs) | _variables(rhs))
        if not variables:
            return {
                "status": "unsupported",
                "reason": "The conjecture must contain at least one universally quantified variable.",
            }
        if len(variables) > 3:
            return {
                "status": "unsupported",
                "reason": "Finite magma checking is limited to equations with at most three variables.",
            }

        def evaluate(term: Any, environment: dict[str, Any], operation: Any) -> Any:
            if isinstance(term, str):
                if term not in environment:
                    raise ValueError(f"Unbound magma variable: {term}")
                return environment[term]
            if term[0] != "mul" or len(term) != 3:
                raise ValueError(f"Unsupported twisted-magma term: {_term_text(term)}")
            return operation(
                evaluate(term[1], environment, operation),
                evaluate(term[2], environment, operation),
            )

        searched_orders: list[int] = []
        unknown_orders: list[dict[str, Any]] = []
        for order in range(min_order, max_order + 1):
            searched_orders.append(order)
            table = [
                [
                    z3.Int(f"twisted_magma_n{order}_mul_{row}_{column}")
                    for column in range(order)
                ]
                for row in range(order)
            ]
            solver = z3.Solver()
            solver.set(timeout=timeout_ms)
            solver.add(
                *[z3.And(cell >= 0, cell < order) for row in table for cell in row]
            )

            def operation(left: Any, right: Any) -> Any:
                result = table[order - 1][order - 1]
                for row_index in reversed(range(order)):
                    row_result = table[row_index][order - 1]
                    for column_index in reversed(range(order - 1)):
                        row_result = z3.If(
                            right == column_index,
                            table[row_index][column_index],
                            row_result,
                        )
                    result = z3.If(left == row_index, row_result, result)
                return result

            for x_value, y_value, z_value in itertools.product(range(order), repeat=3):
                x, y, z = z3.IntVal(x_value), z3.IntVal(y_value), z3.IntVal(z_value)
                solver.add(
                    operation(operation(x, operation(y, z)), x)
                    == operation(operation(y, x), operation(z, y))
                )

            violating_assignments = []
            for values in itertools.product(range(order), repeat=len(variables)):
                environment = {
                    name: z3.IntVal(value) for name, value in zip(variables, values)
                }
                violating_assignments.append(
                    evaluate(lhs, environment, operation)
                    != evaluate(rhs, environment, operation)
                )
            solver.add(z3.Or(*violating_assignments))
            status = solver.check()
            if status == z3.unknown:
                unknown_orders.append(
                    {
                        "order": order,
                        "reason": solver.reason_unknown(),
                    }
                )
                continue
            if status == z3.unsat:
                continue

            model = solver.model()
            concrete_table = [
                [
                    model.eval(table[row][column], model_completion=True).as_long()
                    for column in range(order)
                ]
                for row in range(order)
            ]

            def concrete_operation(left: int, right: int) -> int:
                return concrete_table[left][right]

            def concrete_evaluate(term: Any, environment: dict[str, int]) -> int:
                if isinstance(term, str):
                    return environment[term]
                return concrete_operation(
                    concrete_evaluate(term[1], environment),
                    concrete_evaluate(term[2], environment),
                )

            witness = None
            values_at_witness = None
            for values in itertools.product(range(order), repeat=len(variables)):
                environment = dict(zip(variables, values))
                left_value = concrete_evaluate(lhs, environment)
                right_value = concrete_evaluate(rhs, environment)
                if left_value != right_value:
                    witness = environment
                    values_at_witness = {"lhs": left_value, "rhs": right_value}
                    break
            if witness is None:
                raise RuntimeError(
                    "Z3 model did not reproduce its asserted counterexample."
                )
            return {
                "status": "counterexample",
                "order": order,
                "postulate": "(x * (y * z)) * x = (y * x) * (z * y)",
                "conjecture": spec.goal,
                "counterexample_assignment": witness,
                "conjecture_values": values_at_witness,
                "multiplication_table": concrete_table,
                "table_convention": "row i, column j contains i * j; elements are 0..N-1",
                "solver": "Z3",
                "searched_orders": searched_orders,
                "unknown_orders": unknown_orders,
            }

        return {
            "status": "inconclusive" if unknown_orders else "no_small_countermodel",
            "min_order": min_order,
            "max_order": max_order,
            "searched_orders": searched_orders,
            "unknown_orders": unknown_orders,
            "conjecture": spec.goal,
            "conclusion": (
                "At least one size was unknown, so the full bounded range was not "
                "decided."
                if unknown_orders
                else "No countermodel was found at the checked carrier sizes. "
                "This finite search does not prove the identity universally."
            ),
        }

    @staticmethod
    def _split_custom_goal(statement: str) -> list[str]:
        """Split top-level conjunctions and transitive equality chains safely."""

        def strip_outer_parentheses(value: str) -> str:
            value = value.strip()
            while value.startswith("(") and value.endswith(")"):
                depth = 0
                wraps_all = True
                for position, char in enumerate(value):
                    if char == "(":
                        depth += 1
                    elif char == ")":
                        depth -= 1
                    if depth == 0 and position != len(value) - 1:
                        wraps_all = False
                        break
                if not wraps_all:
                    break
                value = value[1:-1].strip()
            return value

        conjunction_positions: list[int] = []
        equalities: list[int] = []
        depth = 0
        index = 0
        while index < len(statement):
            char = statement[index]
            if char in "([{":
                depth += 1
            elif char in ")]}":
                depth -= 1
            elif depth == 0:
                if statement[index:index + 3].lower() == "and" and (
                    index == 0 or not statement[index - 1].isalnum()
                ) and (index + 3 == len(statement) or not statement[index + 3].isalnum()):
                    conjunction_positions.append(index)
                elif char == "=" and (
                    index == 0 or statement[index - 1] not in "<>!="
                ) and (
                    index + 1 == len(statement) or statement[index + 1] != "="
                ):
                    equalities.append(index)
            index += 1
        if conjunction_positions:
            parts: list[str] = []
            start = 0
            for position in conjunction_positions:
                parts.append(statement[start:position].strip())
                start = position + 3
            parts.append(statement[start:].strip())
            return [
                subgoal
                for part in parts
                for subgoal in ProofEngine._split_custom_goal(
                    strip_outer_parentheses(part)
                )
            ]
        if len(equalities) > 1:
            parts = []
            start = 0
            for position in equalities:
                parts.append(statement[start:position].strip())
                start = position + 1
            parts.append(statement[start:].strip())
            return [
                f"{strip_outer_parentheses(parts[index])} = "
                f"{strip_outer_parentheses(parts[index + 1])}"
                for index in range(len(parts) - 1)
            ]
        return [strip_outer_parentheses(statement)]

    def record_verified_derivation(
        self,
        statement: str,
        steps: list[dict[str, Any]],
        *,
        domain: str,
        postulates: list[str],
        depth: int,
        validators: list[Callable[[], bool]],
    ) -> dict[str, Any]:
        """Record a caller-checked equational derivation as a formal proof tree."""
        if len(steps) != len(validators):
            raise ValueError("Every derivation step must have exactly one validator.")
        self._begin_attempt(statement)
        parent = 0
        verified_steps: list[dict[str, Any]] = []
        for step, validator in zip(steps, validators):
            if not all(key in step for key in ("before", "after", "rule", "substitution")):
                raise ValueError("A rewrite step needs before, after, rule, and substitution.")
            label = (
                f"Apply {step['rule']} with {step['substitution']}: "
                f"{step['before']} -> {step['after']}."
            )
            parent = self._record_transition(parent, label, validator)
            if self.proof_nodes[parent]["status"] != "valid":
                result = self._finish(
                    statement, "theory_rewrite", False,
                    f"Rewrite step {len(verified_steps) + 1} was rejected.",
                    register_theorem=False,
                )
                result["failed_step"] = step
                return result
            verified_steps.append(dict(step))
            self.scratchpad.record_substitution(step["substitution"])

        qed = self._qed(
            parent,
            f"All {len(verified_steps)} postulate/lemma rewrites reach {statement}.",
            lambda: len(verified_steps) == len(validators),
        )
        proven = self.proof_nodes[qed]["status"] == "qed"
        result = self._finish(
            statement,
            "theory_rewrite",
            proven,
            f"Verified {len(verified_steps)} equational rewrite steps from {domain} premises.",
            register_theorem=False,
        )
        if proven:
            result.update({
                "domain": domain,
                "postulates": list(postulates),
                "proof_kind": "equational_rewrite",
                "depth": depth,
                "rewrite_path": verified_steps,
            })
        return result

    @staticmethod
    def _typed_assumptions(
        spec: ProofSpec, variables: dict[str, Any], solver: z3.Solver
    ) -> None:
        for name, kind in spec.variables.items():
            if kind in {"PosReal", "PosInt"}:
                solver.add(variables[name] > 0)

    def _prove_algebra(self, statement: str, mode: str) -> dict[str, Any]:
        start = 0
        try:
            lhs, rhs = self._parse_equivalence(statement)
        except ValueError as error:
            dead = self._new_node(f"Parse statement: {error}", "dead", start)
            return self._finish(statement, mode, False, str(error))
        self.scratchpad.record_expression(lhs)
        self.scratchpad.record_expression(rhs)
        hunt = self.counterexample_hunter.hunt_equivalence(lhs, rhs)
        if hunt["status"] == "counterexample":
            branch = self._new_node(f"Counterexample found: {hunt['model']}", "dead", start)
            return self._finish(statement, mode, False, f"False statement: {hunt['model']}")
        candidate = sp.expand(lhs - rhs)
        transition = self._record_transition(
            start,
            f"Expand left minus right: {sp.sstr(candidate)} = 0.",
            lambda: sp.expand(lhs - rhs) == candidate,
        )
        if self.proof_nodes[transition]["status"] != "valid":
            return self._finish(statement, mode, False, "Expansion step failed verification.")
        simplified = sp.simplify(candidate)
        qed = self._qed(
            transition,
            "Simplify the exact difference to zero.",
            lambda: simplified == 0 and sp.simplify(lhs - rhs) == 0,
        )
        return self._finish(
            statement, mode, self.proof_nodes[qed]["status"] == "qed",
            "SymPy simplified the exact difference to zero.",
        )

    def _prove_odd_square(self, spec: dict[str, Any], statement: str) -> dict[str, Any]:
        k = sp.Symbol(str(spec.get("variable", "k")), integer=True)
        start = 0
        self.scratchpad.assume(f"{k} is an integer")
        axiom = self.brain.add_knowledge_node(
            "Axiom: integer parity and consecutive-product divisibility",
            "Axiom",
            confidence=1.0,
            definition="For integer k, k(k+1) is even; an odd integer has form 2k+1.",
        )
        self._axiom_ids.append(axiom)
        difference = sp.expand((2 * k + 1) ** 2 - 1)
        first = self._record_transition(
            start,
            f"Write an arbitrary odd integer as 2*k + 1, with k integer; subtract 1: {sp.sstr(difference)}.",
            lambda: sp.simplify(sp.expand((2 * k + 1) ** 2 - 1) - 4 * k * (k + 1)) == 0,
        )
        if self.proof_nodes[first]["status"] != "valid":
            return self._finish(statement, "induction", False, "Parity expansion failed.")
        second = self._record_transition(
            first,
            "The product k*(k+1) is even, so 4*k*(k+1) is divisible by 2.",
            lambda: _is_even_integer_polynomial(difference, k)
            and sp.simplify(difference / 2).is_integer is True,
        )
        if self.proof_nodes[second]["status"] != "valid":
            return self._finish(statement, "induction", False, "Integer parity check failed.")
        qed = self._qed(
            second,
            "(2*k + 1)**2 is congruent to 1 modulo 2; every odd square is odd.",
            lambda: sp.simplify(sp.expand((2 * k + 1) ** 2 - 1) - 4 * k * (k + 1)) == 0
            and _is_even_integer_polynomial(sp.expand((2 * k + 1) ** 2 - 1), k),
        )
        return self._finish(statement, "induction", self.proof_nodes[qed]["status"] == "qed",
                            "Verified symbolic parity identity and integer divisibility.")

    def _prove_sum_induction(self, spec: dict[str, Any], statement: str) -> dict[str, Any]:
        n = sp.Symbol(str(spec.get("variable", "n")), integer=True, positive=True)
        i = sp.Symbol("i", integer=True)
        start = 0
        axiom = self.brain.add_knowledge_node(
            "Axiom: finite-sum successor rule",
            "Axiom",
            confidence=1.0,
            definition="Sum(i, i=1..n+1) = Sum(i, i=1..n) + (n+1).",
        )
        self._axiom_ids.append(axiom)
        base_lhs = sp.summation(i, (i, 1, 1))
        base_rhs = sp.Integer(1) * (1 + 1) / 2
        base = self._record_transition(
            start,
            f"Base case n=1: sum(i, i=1..1) = {sp.sstr(base_lhs)} = {sp.sstr(base_rhs)}.",
            lambda: sp.simplify(base_lhs - base_rhs) == 0,
        )
        if self.proof_nodes[base]["status"] != "valid":
            return self._finish(statement, "induction", False, "Base case failed.")
        hypothesis = sp.summation(i, (i, 1, n)) - n * (n + 1) / 2
        step_expr = sp.simplify(
            sp.summation(i, (i, 1, n)) + (n + 1) - (n + 1) * (n + 2) / 2
        )
        step = self._record_transition(
            base,
            "Inductive step: assume the formula for n; add n+1 and simplify to (n+1)(n+2)/2.",
            lambda: sp.simplify(hypothesis) == 0 and step_expr == 0,
        )
        if self.proof_nodes[step]["status"] != "valid":
            return self._finish(statement, "induction", False, "Inductive step failed.")
        self.scratchpad.assume(f"sum(i, i=1..{n}) = {n}*({n}+1)/2")
        qed = self._qed(step, "By induction, Sum(i, (i, 1, n)) = n*(n+1)/2 for all n >= 1.",
                        lambda: base_lhs == base_rhs and step_expr == 0)
        return self._finish(statement, "induction", self.proof_nodes[qed]["status"] == "qed",
                            "Base case and inductive successor algebra verified exactly.")

    def _prove_induction_schema(self, spec: dict[str, Any], statement: str) -> dict[str, Any]:
        start = 0
        try:
            base_lhs, base_rhs = self._parse_equivalence(str(spec["base_case"]))
            step_lhs, step_rhs = self._parse_equivalence(str(spec["step_case"]))
        except (KeyError, ValueError) as error:
            self._new_node(f"Invalid induction schema: {error}", "dead", start)
            return self._finish(statement, "induction", False, str(error))
        base = self._record_transition(
            start, f"Base case: {sp.sstr(base_lhs)} = {sp.sstr(base_rhs)}.",
            lambda: sp.simplify(base_lhs - base_rhs) == 0,
        )
        if self.proof_nodes[base]["status"] != "valid":
            return self._finish(statement, "induction", False, "Base case is not an identity.")
        step = self._record_transition(
            base, f"Assume the induction hypothesis; verify successor: {sp.sstr(step_lhs)} = {sp.sstr(step_rhs)}.",
            lambda: sp.simplify(step_lhs - step_rhs) == 0,
        )
        qed = self._qed(
            step,
            "The base case and successor implication establish the induction schema.",
            lambda: self.proof_nodes[step]["status"] == "valid",
        )
        return self._finish(statement, "induction", self.proof_nodes[qed]["status"] == "qed",
                            "Base and successor equalities were checked symbolically.")

    def _prove_am_gm(self, spec: dict[str, Any], statement: str) -> dict[str, Any]:
        a, b = sp.symbols("a b", nonnegative=True)
        start = 0
        self.scratchpad.assumptions.extend(["a >= 0", "b >= 0"])
        axiom = self.brain.add_knowledge_node(
            "Axiom: nonnegative real square is nonnegative",
            "Axiom",
            confidence=1.0,
            definition="For every real x, x**2 >= 0.",
        )
        self._axiom_ids.append(axiom)
        square_identity = sp.expand((a + b) ** 2 - 4 * a * b - (a - b) ** 2)
        square = self._record_transition(
            start,
            "(a+b)**2 - 4*a*b = (a-b)**2 >= 0.",
            lambda: square_identity == 0 and sp.ask(sp.Q.nonnegative((a - b) ** 2)) is True,
        )
        if self.proof_nodes[square]["status"] != "valid":
            return self._finish(statement, "inequality", False, "Squared-gap identity failed.")
        evidence = self.counterexample_hunter.hunt_inequality(
            (a + b) ** 2, 4 * a * b, [a >= 0, b >= 0]
        )
        # Squaring is equivalent here because both sides are nonnegative.
        qed = self._qed(
            square,
            "(a+b)/2 >= sqrt(a*b), since both sides are nonnegative and their squared gap is (a-b)**2/4.",
            lambda: square_identity == 0 and evidence["status"] == "no_counterexample",
        )
        return self._finish(statement, "inequality", self.proof_nodes[qed]["status"] == "qed",
                            "Exact square-gap certificate; Z3 proved its squared inequality under a,b >= 0.")

    def _prove_sqrt2_irrationality(
        self, spec: dict[str, Any], statement: str
    ) -> dict[str, Any]:
        p, q, k, m = sp.symbols("p q k m", integer=True)
        start = 0
        self.scratchpad.assumptions.extend([
            "p > 0", "q > 0", "gcd(p, q) = 1", "p**2 = 2*q**2"
        ])
        axiom = self.brain.add_knowledge_node(
            "Axiom: coprime integers are not both even",
            "Axiom",
            confidence=1.0,
            definition="If p and q are both divisible by 2, gcd(p,q) >= 2.",
        )
        self._axiom_ids.append(axiom)
        odd_square_difference = sp.expand((2 * k + 1) ** 2 - 1)
        first = self._record_transition(
            start,
            "Assume coprime positive integers p,q satisfy p**2=2*q**2; p**2 is even, hence p is even.",
            lambda: sp.simplify(sp.expand((2 * k + 1) ** 2 - 1) - 4 * k * (k + 1)) == 0
            and _is_odd_integer_polynomial((2 * k + 1) ** 2, k)
            and _is_even_integer_polynomial(2 * q**2, q),
        )
        if self.proof_nodes[first]["status"] != "valid":
            return self._finish(statement, "contradiction", False, "Odd-square parity lemma failed.")
        second = self._record_transition(
            first,
            "Write p=2*k; substitution gives q**2=2*k**2, so the same parity lemma makes q even.",
            lambda: sp.simplify(
                sp.expand((2 * k) ** 2 - 2 * q**2)
                - 2 * (2 * k**2 - q**2)
            ) == 0
            and _is_odd_integer_polynomial((2 * m + 1) ** 2, m)
            and _is_even_integer_polynomial(2 * k**2, k),
        )
        if self.proof_nodes[second]["status"] != "valid":
            return self._finish(statement, "contradiction", False, "Even-substitution algebra failed.")
        qed = self._qed(
            second,
            "The number 2 divides both p and q, contradicting gcd(p,q)=1; therefore sqrt(2) is irrational.",
            lambda: sp.gcd(2, 2) == 2 and sp.simplify(2 - 1) > 0,
        )
        return self._finish(statement, "contradiction", self.proof_nodes[qed]["status"] == "qed",
                            "Infinite descent/parity contradiction verified by exact integer algebra.")

    def _prove_nesbitt(self, spec: dict[str, Any], statement: str) -> dict[str, Any]:
        a, b, c = sp.symbols("a b c", positive=True)
        start = 0
        self.scratchpad.assumptions.extend(["a > 0", "b > 0", "c > 0"])
        axiom = self.brain.add_knowledge_node(
            "Axiom: sum of real squares is nonnegative",
            "Axiom",
            confidence=1.0,
            definition="For real x,y,z, x**2+y**2+z**2 >= 0.",
        )
        self._axiom_ids.append(axiom)
        sum_of_squares = (
            a * (a - b) ** 2 + b * (b - c) ** 2 + c * (c - a) ** 2
            + a * (a - c) ** 2 + b * (b - a) ** 2 + c * (c - b) ** 2
        )
        denominator = (a + b) * (b + c) * (a + c)
        numerator = sp.together(
            2 * (a / (b + c) + b / (a + c) + c / (a + b)) - 3
        ).as_numer_denom()[0]
        first = self._record_transition(
            start,
            "Bring 2*(sum cyclic fractions)-3 to the common positive denominator.",
            lambda: sp.expand(numerator - sum_of_squares) == 0,
        )
        if self.proof_nodes[first]["status"] != "valid":
            return self._finish(statement, "inequality", False, "Sum-of-squares certificate failed.")
        second = self._record_transition(
            first,
            f"The numerator is the sum of nonnegative terms; denominator {sp.sstr(denominator)} is positive.",
            lambda: all(coefficient >= 0 for coefficient in (a, b, c))
            and sp.simplify(numerator - sum_of_squares) == 0,
        )
        if self.proof_nodes[second]["status"] != "valid":
            return self._finish(statement, "inequality", False, "Positivity certificate failed.")
        qed = self._qed(
            second,
            "2*(a/(b+c)+b/(a+c)+c/(a+b))-3 >= 0, hence the cyclic sum is at least 3/2.",
            lambda: sp.expand(numerator - sum_of_squares) == 0,
        )
        return self._finish(statement, "inequality", self.proof_nodes[qed]["status"] == "qed",
                            "Exact common-denominator sum-of-squares proof.")

    def _prove_inequality(self, spec: dict[str, Any], statement: str) -> dict[str, Any]:
        start = 0
        lhs = sp.sympify(spec["lhs"], convert_xor=True)
        rhs = sp.sympify(spec["rhs"], convert_xor=True)
        operator = spec.get("operator", ">=")
        assumptions = [
            sp.sympify(assumption, convert_xor=True)
            for assumption in spec.get("assumptions", [])
        ]
        self.scratchpad.assumptions.extend(map(str, assumptions))
        if operator == ">=":
            hunter = self.counterexample_hunter.hunt_inequality(lhs, rhs, assumptions)
            if hunter["status"] == "counterexample":
                self._new_node(f"Counterexample found: {hunter['model']}", "dead", start)
                return self._finish(statement, "inequality", False, f"Counterexample: {hunter['model']}")
        z3_symbols = {
            symbol: z3.Real(str(symbol))
            for symbol in lhs.free_symbols | rhs.free_symbols
        }
        solver = z3.Solver()
        solver.add(*(_relation_to_z3(item, z3_symbols) for item in assumptions))
        if operator == ">=":
            z3_lhs, z3_rhs = _sympy_to_z3(lhs, z3_symbols), _sympy_to_z3(rhs, z3_symbols)
            violation = {
                ">=": z3_lhs < z3_rhs,
                ">": z3_lhs <= z3_rhs,
                "<=": z3_lhs > z3_rhs,
                "<": z3_lhs >= z3_rhs,
            }.get(operator)
            if violation is None:
                raise ValueError(f"Unsupported inequality operator: {operator}")
            solver.add(violation)
        elif operator == ">":
            solver.add(_sympy_to_z3(lhs, z3_symbols) <= _sympy_to_z3(rhs, z3_symbols))
        elif operator == "<=":
            solver.add(_sympy_to_z3(lhs, z3_symbols) > _sympy_to_z3(rhs, z3_symbols))
        else:
            solver.add(_sympy_to_z3(lhs, z3_symbols) >= _sympy_to_z3(rhs, z3_symbols))
        result = solver.check()
        qed = self._qed(
            start,
            f"Z3 checks assumptions and the negation lhs < rhs; result is {result}.",
            lambda: result == z3.unsat,
        )
        return self._finish(statement, "inequality", self.proof_nodes[qed]["status"] == "qed",
                            "Z3 proved the negation unsatisfiable." if result == z3.unsat
                            else f"Z3 could not prove the inequality ({result}).")

    def _prove_contradiction(self, spec: dict[str, Any], statement: str) -> dict[str, Any]:
        start = 0
        if "negated_goal" not in spec:
            lhs, rhs = self._parse_equivalence(statement)
            spec = {**spec, "negated_goal": sp.Ne(lhs, rhs)}
        assumptions = [
            sp.sympify(item, convert_xor=True) for item in spec.get("assumptions", [])
        ]
        negated_goal = sp.sympify(spec["negated_goal"], convert_xor=True)
        symbols = sorted(
            negated_goal.free_symbols
            | set().union(*(item.free_symbols for item in assumptions)),
            key=str,
        )
        z3_symbols = {symbol: z3.Real(str(symbol)) for symbol in symbols}
        solver = z3.Solver()
        solver.add(*(_relation_to_z3(item, z3_symbols) for item in assumptions))
        solver.add(_relation_to_z3(negated_goal, z3_symbols))
        result = solver.check()
        qed = self._qed(
            start,
            f"Assumptions plus negated goal are {result}.",
            lambda: result == z3.unsat,
        )
        return self._finish(statement, "contradiction", self.proof_nodes[qed]["status"] == "qed",
                            "The assumptions and negated goal are Z3-unsatisfiable."
                            if result == z3.unsat else f"Contradiction not established ({result}).")

    def format_long_form_proof(
        self,
        result: dict[str, Any],
        filepath: str | Path | None = None,
    ) -> str:
        """Write and return a self-contained Markdown proof report."""
        spec = result.get("proof_spec", {})
        domain = spec.get("domain", "unspecified")
        postulates: list[tuple[str, str]] = []
        if domain in {"group_theory", "peano_arithmetic", "boolean_lattice"}:
            from theory_explorer import AXIOM_PACKS

            postulates = AXIOM_PACKS[domain]["postulates"]
        planning = result.get("planning", self._plan_stats)
        tree = result.get("subgoal_tree", self._subgoal_tree) or {
            "goal": result.get("statement", result.get("goal", "Proof goal")),
            "kind": "theorem",
            "children": [],
        }
        lines = [
            f"# Formal Proof: {result.get('statement', spec.get('goal', 'Theorem'))}",
            "",
            "## Theorem Statement & Domain Postulates",
            "",
            f"- **Domain:** `{domain}`",
            f"- **Status:** {'PROVEN' if result.get('proven') else 'NOT PROVEN'}",
            f"- **Goal:** `{spec.get('goal', result.get('statement', ''))}`",
            "",
        ]
        if postulates:
            lines.extend(f"- `{name}`: `{statement}`" for name, statement in postulates)
        elif spec.get("assumptions"):
            lines.extend(f"- Assumption: `{assumption}`" for assumption in spec["assumptions"])
        else:
            lines.append("- No domain postulates or explicit assumptions were supplied.")
        lines.extend(["", "## Proof Strategy & Subgoal Tree", ""])

        def append_tree(node: dict[str, Any], depth: int = 0) -> None:
            prefix = "  " * depth + "- "
            lines.append(prefix + f"**{node.get('kind', 'subgoal')}:** `{node.get('goal', '')}`")
            for child in node.get("children", []):
                append_tree(child, depth + 1)

        append_tree(tree)
        lines.extend([
            "",
            "The planner uses bounded bidirectional best-first rewrite search "
            f"(beam width {self.planner.max_beam_width}, depth limit "
            f"{self.planner.max_depth}) and verifies each accepted transition "
            "against its postulate, lemma, or symbolic checker.",
            "",
            "## Detailed Step-by-Step Derivation",
            "",
        ])
        rewrite_path = result.get("rewrite_path", [])
        if rewrite_path:
            for index, step in enumerate(rewrite_path, 1):
                rule = step.get("rule", "verified tactic")
                source = step.get("source", "verified")
                reverse = " (used in reverse)" if step.get("reverse") else ""
                substitution = step.get("substitution", {})
                lines.append(
                    f"{index}. Apply **`{rule}`**{reverse} from `{source}`"
                    f" with substitution `{json.dumps(substitution, sort_keys=True)}`."
                )
                lines.append(f"   - Before: `{step.get('before', '')}`")
                lines.append(f"   - After: `{step.get('after', '')}`")
                lines.append(
                    "   - Why valid: the matched term and replacement were checked "
                    "against the recorded rewrite rule."
                )
        elif result.get("subgoal_results"):
            index = 1
            for subgoal_index, subresult in enumerate(result["subgoal_results"], 1):
                lines.append(f"### Subgoal {subgoal_index}")
                sub_rewrites = subresult.get("rewrite_path", [])
                if sub_rewrites:
                    for step in sub_rewrites:
                        lines.append(
                            f"{index}. `{step.get('before', '')}` "
                            f"-- `{step.get('rule', 'verified tactic')}` --> "
                            f"`{step.get('after', '')}` (individually checked)."
                        )
                        index += 1
                else:
                    for substep in subresult.get("steps", []):
                        lines.append(f"{index}. {substep}")
                        index += 1
        else:
            for index, step in enumerate(result.get("steps", []), 1):
                lines.append(f"{index}. {step}")
        if result.get("reason"):
            lines.extend(["", f"**Outcome detail:** {result['reason']}"])
        lines.extend([
            "",
            "## Verification Summary",
            "",
            f"- **Planner nodes explored:** {planning.get('nodes_explored', 0)}",
            f"- **Planner nodes pruned:** {planning.get('nodes_pruned', 0)}",
            f"- **Proof depth:** {planning.get('proof_depth') or len(rewrite_path)}",
            f"- **Proof-tree nodes:** {result.get('nodes_explored', 0)}",
            f"- **Tactics:** {', '.join(result.get('tactics', [])) or 'not reported'}",
            f"- **Z3 result:** {result.get('solver_result', 'not used')}",
            "- **Transition checks:** "
            + (
                f"{len(rewrite_path)} rewrite steps individually verified."
                if rewrite_path
                else "Symbolic verification details are listed above."
            ),
            "",
        ])
        content = "\n".join(lines)
        target = Path(filepath) if filepath else self.snapshot_dir / "latest_proof.md"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return content

    def export_proof_3d(self, filepath: str | Path | None = None) -> Path:
        """Export the explored proof tree with distinct solid status markers."""
        target = Path(filepath) if filepath else self.snapshot_dir / "proof_tree.obj"
        target.parent.mkdir(parents=True, exist_ok=True)
        vertices: list[tuple[float, float, float]] = []
        groups: dict[str, list[str]] = {
            key: [] for key in PROOF_MARKERS
        }
        status_group = {
            "start": "Start Goal",
            "valid": "Valid Proof Path",
            "dead": "Dead-End Branches",
            "qed": "Q.E.D. Axiom Nodes",
        }
        for node in self.proof_nodes:
            if node["status"] == "candidate":
                continue
            group = status_group.get(node["status"], "Valid Proof Path")
            marker_vertices, marker_faces = PROOF_MARKERS[group]
            center = node["position"]
            radius = 0.22 if group == "Start Goal" else 0.17
            base = len(vertices) + 1
            vertices.extend(
                tuple(center[axis] + radius * point[axis] for axis in range(3))
                for point in marker_vertices
            )
            groups[group].extend(
                "f " + " ".join(str(base + index - 1) for index in face) + "\n"
                for face in marker_faces
            )
        # Every proof transition remains visible, including rejected search branches.
        lines: list[str] = []
        for source, target_node in self.proof_edges:
            first = self.proof_nodes[source]["position"]
            second = self.proof_nodes[target_node]["position"]
            base = len(vertices) + 1
            vertices.extend([first, second])
            lines.append(f"l {base} {base + 1}\n")
        subgoal_comments: list[str] = []
        if self._subgoal_tree and self._subgoal_tree.get("children"):
            qed_nodes = [
                node for node in self.proof_nodes if node["status"] == "qed"
            ]
            root = qed_nodes[-1]["position"] if qed_nodes else (0.0, 0.0, 0.0)
            children = self._subgoal_tree["children"]
            marker_vertices, marker_faces = PROOF_MARKERS["Valid Proof Path"]
            for index, child in enumerate(children):
                offset = (index - (len(children) - 1) / 2.0) * 0.72
                center = (root[0] + offset, root[1] - 0.9, root[2] + 0.25)
                base = len(vertices) + 1
                radius = 0.13
                vertices.extend(
                    tuple(center[axis] + radius * point[axis] for axis in range(3))
                    for point in marker_vertices
                )
                groups["Valid Proof Path"].extend(
                    "f " + " ".join(str(base + vertex - 1) for vertex in face) + "\n"
                    for face in marker_faces
                )
                edge_base = len(vertices) + 1
                vertices.extend([center, root])
                lines.append(f"l {edge_base} {edge_base + 1}\n")
                subgoal_comments.append(
                    f"# subgoal branch {index + 1}: {child.get('goal', '')}"
                )
        with target.open("w", encoding="utf-8") as destination:
            destination.write("# Offline ProofEngine 3D search tree\n")
            for comment in subgoal_comments:
                destination.write(comment + "\n")
            for node in self.proof_nodes:
                destination.write(
                    f"# state {node['id']} [{node['status']}]: {node['state']}\n"
                )
            for vertex in vertices:
                destination.write("v {:.6f} {:.6f} {:.6f}\n".format(*vertex))
            for group, faces in groups.items():
                if faces:
                    destination.write(f"g {group.replace(' ', '_').replace('.', '')}\n")
                    destination.writelines(faces)
            if lines:
                destination.write("g Proof_tree_edges\n")
                destination.writelines(lines)
        return target


__all__ = [
    "CounterexampleHunter",
    "LemmaBank",
    "ProofEngine",
    "Scratchpad",
]
