"""Offline, postulate-only equational discovery and proof-ladder export."""

from __future__ import annotations

import ast
import itertools
import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from brain_engine import SpatialBrain
from export_3d import export_brain_to_obj
from proof_engine import LemmaBank, ProofEngine


Term = str | tuple[Any, ...]


@dataclass(frozen=True)
class Postulate:
    name: str
    statement: str
    lhs: Term
    rhs: Term
    metavariables: frozenset[str]


@dataclass(frozen=True)
class RewriteRule:
    name: str
    statement: str
    lhs: Term
    rhs: Term
    metavariables: frozenset[str]
    source: str
    depth: int = 0


@dataclass(frozen=True)
class Rewrite:
    before: Term
    after: Term
    rule: RewriteRule
    substitution: dict[str, Term]
    position: tuple[int, ...]
    reverse: bool


def _term_text(term: Term) -> str:
    if isinstance(term, str):
        return term
    operator, *arguments = term
    if operator == "mul":
        return f"({_term_text(arguments[0])}*{_term_text(arguments[1])})"
    if operator == "add":
        return f"({_term_text(arguments[0])}+{_term_text(arguments[1])})"
    if operator == "or":
        return f"OR({_term_text(arguments[0])},{_term_text(arguments[1])})"
    if operator == "not":
        return f"NOT({_term_text(arguments[0])})"
    if operator in {"inv", "S"}:
        return f"{operator}({_term_text(arguments[0])})"
    if operator == "zero":
        return "0"
    return f"{operator}({','.join(_term_text(argument) for argument in arguments)})"


def _parse_term(source: str) -> Term:
    tree = ast.parse(source.strip(), mode="eval").body

    def convert(node: ast.AST) -> Term:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Constant) and node.value == 0:
            return "0"
        if isinstance(node, ast.BinOp):
            if isinstance(node.op, ast.Mult):
                return ("mul", convert(node.left), convert(node.right))
            if isinstance(node.op, ast.Add):
                return ("add", convert(node.left), convert(node.right))
            raise ValueError(f"Unsupported term operator in {source!r}")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            name = node.func.id.lower()
            if name in {"or", "or_"}:
                name = "or"
            elif name in {"not", "not_"}:
                name = "not"
            else:
                name = node.func.id
            return (name, *(convert(argument) for argument in node.args))
        raise ValueError(f"Unsupported term syntax in {source!r}")

    return convert(tree)


def _equation(statement: str) -> tuple[Term, Term]:
    sides = re.split(r"\s*(?:==|=)\s*", statement, maxsplit=1)
    if len(sides) != 2:
        raise ValueError(f"Postulate must be an equality: {statement}")
    return _parse_term(sides[0]), _parse_term(sides[1])


def _make_postulate(name: str, statement: str) -> Postulate:
    lhs, rhs = _equation(statement)
    metavariables = _variables(lhs) | _variables(rhs)
    constants = {"e", "0", "True", "False"}
    return Postulate(name, statement, lhs, rhs, frozenset(metavariables - constants))


def _variables(term: Term) -> set[str]:
    if isinstance(term, str):
        return {term} if term.isidentifier() else set()
    result: set[str] = set()
    for argument in term[1:]:
        result.update(_variables(argument))
    return result


def _subterms(term: Term, position: tuple[int, ...] = ()) -> Iterable[tuple[tuple[int, ...], Term]]:
    yield position, term
    if not isinstance(term, str):
        for index, child in enumerate(term[1:]):
            yield from _subterms(child, position + (index,))


def _at(term: Term, position: tuple[int, ...]) -> Term:
    current = term
    for index in position:
        if isinstance(current, str):
            raise ValueError("Rewrite position points beyond a term leaf.")
        current = current[index + 1]
    return current


def _replace(term: Term, position: tuple[int, ...], replacement: Term) -> Term:
    if not position:
        return replacement
    if isinstance(term, str):
        raise ValueError("Rewrite position points beyond a term leaf.")
    children = list(term[1:])
    children[position[0]] = _replace(children[position[0]], position[1:], replacement)
    return (term[0], *children)


def _match(pattern: Term, value: Term, metavariables: frozenset[str],
           substitution: dict[str, Term] | None = None) -> dict[str, Term] | None:
    result = {} if substitution is None else dict(substitution)
    if isinstance(pattern, str) and pattern in metavariables:
        if pattern in result and result[pattern] != value:
            return None
        result[pattern] = value
        return result
    if isinstance(pattern, str) or isinstance(value, str):
        return result if pattern == value else None
    if pattern[0] != value[0] or len(pattern) != len(value):
        return None
    for pattern_child, value_child in zip(pattern[1:], value[1:]):
        result = _match(pattern_child, value_child, metavariables, result)
        if result is None:
            return None
    return result


def _instantiate(term: Term, substitution: dict[str, Term]) -> Term:
    if isinstance(term, str):
        return substitution.get(term, term)
    return (term[0], *(_instantiate(child, substitution) for child in term[1:]))


def _apply_at(
    term: Term, position: tuple[int, ...], rule: RewriteRule, reverse: bool
) -> tuple[Term, dict[str, Term]] | None:
    lhs, rhs = (rule.rhs, rule.lhs) if reverse else (rule.lhs, rule.rhs)
    matched = _match(lhs, _at(term, position), rule.metavariables)
    if matched is None:
        return None
    updated = _replace(term, position, _instantiate(rhs, matched))
    return updated, matched


def _expand(term: Term, rules: list[RewriteRule]) -> list[Rewrite]:
    result: list[Rewrite] = []
    for position, _ in _subterms(term):
        for rule in rules:
            for reverse in (False, True):
                applied = _apply_at(term, position, rule, reverse)
                if applied is None:
                    continue
                updated, substitution = applied
                if updated != term:
                    result.append(Rewrite(term, updated, rule, substitution, position, reverse))
    return result


def _term_size(term: Term) -> int:
    return 1 if isinstance(term, str) else 1 + sum(_term_size(child) for child in term[1:])


AXIOM_PACKS: dict[str, dict[str, Any]] = {
    "group_theory": {
        "description": "A group-like equational fragment using only the supplied postulates.",
        "postulates": [
            ("associativity", "(a*b)*c = a*(b*c)"),
            ("right_identity", "a*e = a"),
            ("right_inverse", "a*inv(a) = e"),
        ],
        "seeds": [
            "((a*e)*e)",
            "(a*(b*e))",
            "((a*b)*e)",
            "((a*inv(a))*e)",
            "(a*(inv(a)*e))",
            "((a*e)*b)",
        ],
        "concepts": [
            ("Commutator(a,b)", "(a*inv(a))*(b*inv(b))"),
            ("NestedProduct(a,b,c)", "(a*b)*c"),
        ],
    },
    "boolean_lattice": {
        "description": "Boolean OR with commutativity, associativity, and involutive negation.",
        "postulates": [
            ("or_commutativity", "OR(a,b) = OR(b,a)"),
            ("or_associativity", "OR(OR(a,b),c) = OR(a,OR(b,c))"),
            ("negation_involution", "NOT(NOT(a)) = a"),
        ],
        "seeds": [
            "OR(NOT(NOT(a)),b)",
            "OR(NOT(NOT(a)),NOT(NOT(b)))",
            "OR(OR(a,b),c)",
            "OR(c,OR(b,a))",
            "NOT(NOT(NOT(NOT(a))))",
            "OR(OR(NOT(NOT(a)),b),c)",
        ],
        "concepts": [
            ("DoubleNegation(a)", "NOT(NOT(a))"),
            ("XOR(a,b)", "OR(AND(a,NOT(b)),AND(NOT(a),b))"),
        ],
    },
    "peano_arithmetic": {
        "description": "Zero, successor, and recursive addition postulates.",
        "postulates": [
            ("add_zero", "a+0 = a"),
            ("add_successor", "a+S(b) = S(a+b)"),
        ],
        "seeds": [
            "(a+S(0))",
            "(a+S(S(0)))",
            "((a+0)+S(0))",
            "(a+S(b))",
            "((a+S(0))+S(0))",
        ],
        "concepts": [
            ("SuccessorSum(a)", "a+S(0)"),
            ("DoubleSuccessor(a)", "S(S(a))"),
        ],
    },
}


class TheoryExplorer:
    """Discover equational consequences from a selected postulate pack only."""

    def __init__(
        self,
        brain: SpatialBrain,
        *,
        lemma_bank: LemmaBank | None = None,
        lemma_path: str | Path = "brain_snapshots/lemma_bank.json",
        snapshot_dir: str | Path = "brain_snapshots",
        max_rewrites: int = 180,
        max_depth: int = 7,
    ) -> None:
        self.brain = brain
        self.lemma_bank = lemma_bank or LemmaBank(lemma_path)
        self.snapshot_dir = Path(snapshot_dir)
        self.max_rewrites = max_rewrites
        self.max_depth = max_depth
        self.proof_engine = ProofEngine(
            brain,
            lemma_bank=self.lemma_bank,
            lemma_path=lemma_path,
            snapshot_dir=snapshot_dir,
            auto_sync=False,
        )
        self.ladder_nodes: list[dict[str, Any]] = []
        self.ladder_edges: list[tuple[int, int]] = []
        self.invented_concepts: list[str] = []

    def _pack(self, domain: str) -> dict[str, Any]:
        if domain not in AXIOM_PACKS:
            raise ValueError(
                f"Unknown theory domain {domain!r}; choose from {', '.join(AXIOM_PACKS)}."
            )
        return AXIOM_PACKS[domain]

    def _postulates(self, domain: str) -> list[Postulate]:
        return [
            _make_postulate(name, statement)
            for name, statement in self._pack(domain)["postulates"]
        ]

    def _add_ladder_node(
        self, label: str, kind: str, depth: int, parent: int | None = None,
        brain_id: str | None = None,
    ) -> int:
        index = len(self.ladder_nodes)
        self.ladder_nodes.append({
            "id": index,
            "label": label,
            "kind": kind,
            "depth": depth,
            "brain_id": brain_id,
        })
        if parent is not None:
            self.ladder_edges.append((parent, index))
        return index

    def _domain_lemmas(self, domain: str, postulates: list[Postulate]) -> list[RewriteRule]:
        permitted = {postulate.name for postulate in postulates}
        rules = []
        for lemma in self.lemma_bank.get_theory_lemmas(domain):
            if not set(lemma.get("postulates", [])).issubset(permitted):
                continue
            try:
                lhs, rhs = _equation(lemma["statement"])
            except (SyntaxError, ValueError):
                continue
            metavariables = _variables(lhs) | _variables(rhs)
            constants = {"e", "0", "True", "False"}
            rules.append(RewriteRule(
                name=f"lemma:{lemma['statement']}",
                statement=lemma["statement"],
                lhs=lhs,
                rhs=rhs,
                metavariables=frozenset(metavariables - constants),
                source="lemma",
                depth=int(lemma.get("depth", 1)),
            ))
        return rules

    @staticmethod
    def _rewrite_rules(
        postulates: list[Postulate], lemmas: list[RewriteRule]
    ) -> list[RewriteRule]:
        rules = [
            RewriteRule(
                postulate.name,
                postulate.statement,
                postulate.lhs,
                postulate.rhs,
                postulate.metavariables,
                "postulate",
            )
            for postulate in postulates
        ] + lemmas
        right_inverse = next(
            (postulate for postulate in postulates if postulate.name == "right_inverse"),
            None,
        )
        if right_inverse is not None:
            variable = sorted(right_inverse.metavariables)[0]
            substitution = {variable: ("inv", variable)}
            rules.append(RewriteRule(
                name=f"postulate_instance:{right_inverse.name}:inv({variable})",
                statement=f"e = inv({variable})*inv(inv({variable}))",
                lhs=right_inverse.rhs,
                rhs=_instantiate(right_inverse.lhs, substitution),
                metavariables=frozenset({variable}),
                source="postulate_instance",
            ))
        return rules

    def _find_path(
        self,
        start: Term,
        goal: Term,
        rules: list[RewriteRule],
        *,
        max_depth: int | None = None,
    ) -> list[Rewrite] | None:
        if start == goal:
            return []
        depth_limit = self.max_depth if max_depth is None else max_depth
        queue: list[tuple[Term, list[Rewrite]]] = [(start, [])]
        seen = {start}
        cursor = 0
        while cursor < len(queue) and len(seen) <= self.max_rewrites:
            current, path = queue[cursor]
            cursor += 1
            if len(path) >= depth_limit:
                continue
            for rewrite in _expand(current, rules):
                if rewrite.after == goal:
                    return [*path, rewrite]
                if rewrite.after in seen:
                    continue
                seen.add(rewrite.after)
                queue.append((rewrite.after, [*path, rewrite]))
                if len(seen) >= self.max_rewrites:
                    break
        return None

    def _seed_terms(self, domain: str, postulates: list[Postulate]) -> list[Term]:
        terms = [
            _parse_term(source) for source in self._pack(domain).get("seeds", [])
        ]
        for postulate in postulates:
            terms.extend((postulate.lhs, postulate.rhs))
        for lemma in self.lemma_bank.get_theory_lemmas(domain):
            try:
                terms.extend(_equation(lemma["statement"]))
            except (KeyError, SyntaxError, ValueError):
                continue
        return list(dict.fromkeys(terms))

    def _candidate_theorems(
        self, domain: str, rules: list[RewriteRule], cycles: int
    ) -> list[tuple[Term, Term, list[Rewrite], float]]:
        seeds = self._seed_terms(domain, self._postulates(domain))
        candidates: dict[tuple[Term, Term], tuple[list[Rewrite], float]] = {}
        limit = min(self.max_rewrites, max(35, cycles * 8))
        for seed in seeds:
            queue: list[tuple[Term, list[Rewrite]]] = [(seed, [])]
            seen = {seed}
            cursor = 0
            while cursor < len(queue) and len(seen) < limit:
                term, path = queue[cursor]
                cursor += 1
                if path:
                    pair = (seed, term)
                    if seed != term and len(path) > 1 and _term_size(term) < _term_size(seed):
                        symbol_length = _term_size(seed)
                        score = len(path) * 10.0 / max(symbol_length, 1)
                        prior = candidates.get(pair)
                        if prior is None or len(path) < len(prior[0]):
                            candidates[pair] = (path, score)
                if len(path) >= min(self.max_depth, 5):
                    continue
                for rewrite in _expand(term, rules):
                    if rewrite.after in seen:
                        continue
                    seen.add(rewrite.after)
                    queue.append((rewrite.after, [*path, rewrite]))
        postulate_pairs = {
            (postulate.lhs, postulate.rhs) for postulate in self._postulates(domain)
        } | {
            (postulate.rhs, postulate.lhs) for postulate in self._postulates(domain)
        }
        results = []
        for (lhs, rhs), (discovery_path, score) in candidates.items():
            if (lhs, rhs) in postulate_pairs:
                continue
            path = self._find_path(lhs, rhs, rules)
            if path and len(path) > 1:
                results.append((lhs, rhs, path, score))
        results.sort(key=lambda item: (-item[3], -len(item[2]), _term_text(item[0])))
        return results

    def _validate_rewrite(self, rewrite: Rewrite) -> bool:
        applied = _apply_at(
            rewrite.before, rewrite.position, rewrite.rule, rewrite.reverse
        )
        if (
            applied is None
            or applied[0] != rewrite.after
            or applied[1] != rewrite.substitution
        ):
            return False
        if rewrite.rule.source != "postulate_instance":
            return True
        domain_postulates = [
            postulate
            for pack in AXIOM_PACKS.values()
            for name, statement in pack["postulates"]
            if name in rewrite.rule.name
            for postulate in [_make_postulate(name, statement)]
        ]
        original = next(
            (
                postulate for postulate in domain_postulates
                if f"postulate_instance:{postulate.name}:" in rewrite.rule.name
            ),
            None,
        )
        if original is None:
            return False
        substitution = _match(
            original.lhs, rewrite.rule.rhs, original.metavariables
        )
        return (
            substitution is not None
            and _instantiate(original.rhs, substitution) == rewrite.rule.lhs
        )

    def invent_concepts(
        self, domain: str, rules: list[RewriteRule] | None = None
    ) -> list[str]:
        """Name recurring structures in this domain's axioms and verified lemmas."""
        postulates = self._postulates(domain)
        if rules is None:
            rules = self._rewrite_rules(
                postulates, self._domain_lemmas(domain, postulates)
            )
        corpus: list[Term] = []
        corpus.extend(self._seed_terms(domain, self._postulates(domain)))
        for lemma in self.lemma_bank.get_theory_lemmas(domain):
            try:
                lhs, rhs = _equation(lemma["statement"])
                corpus.extend((lhs, rhs))
                for step in lemma.get("rewrite_path", []):
                    corpus.extend((_parse_term(step["before"]), _parse_term(step["after"])))
            except (KeyError, SyntaxError, ValueError):
                continue
        for rule in rules:
            corpus.extend((rule.lhs, rule.rhs))
        frequencies: Counter[Term] = Counter(
            subterm
            for term in corpus
            for _, subterm in _subterms(term)
            if not isinstance(subterm, str) and _term_size(subterm) >= 3
        )
        invented: list[str] = []
        definitions = self._pack(domain).get("concepts", [])
        for label, definition in definitions:
            term = _parse_term(definition)
            # Concepts are definitions over existing symbols, not additional rewrite axioms.
            if term not in frequencies and not any(
                _term_text(term) in _term_text(existing)
                for existing in frequencies
            ):
                continue
            node_id = self.brain.add_knowledge_node(
                label,
                "Concept",
                confidence=0.8,
                definition=f"[{domain}] Structural concept definition: {label} := {definition}",
            )
            invented.append(label)
            self._add_ladder_node(label, "Concept", 1, brain_id=node_id)
        self.invented_concepts.extend(name for name in invented if name not in self.invented_concepts)
        return invented

    def _export_ladder(
        self, filepath: str | Path, postulate_nodes: list[int]
    ) -> Path:
        path = Path(filepath)
        path.parent.mkdir(parents=True, exist_ok=True)
        vertices: list[tuple[float, float, float]] = []
        faces_by_group: dict[str, list[str]] = {
            "Postulates": [],
            "Concepts": [],
            "Lemmas": [],
            "Theorems": [],
        }
        marker = [
            (1, 0, 0), (-1, 0, 0), (0, 1, 0),
            (0, -1, 0), (0, 0, 1), (0, 0, -1),
        ]
        triangles = [
            (1, 3, 5), (3, 2, 5), (2, 4, 5), (4, 1, 5),
            (3, 1, 6), (2, 3, 6), (4, 2, 6), (1, 4, 6),
        ]
        positions: dict[int, tuple[float, float, float]] = {}
        for node in self.ladder_nodes:
            index = node["id"]
            x = float((index % 9) * 1.8)
            y = float((index // 9) * 1.8)
            z = float(node["depth"]) * 1.7
            center = (x, y, z)
            positions[index] = center
            base = len(vertices) + 1
            radius = 0.22 if node["kind"] == "Postulate" else 0.16
            vertices.extend(
                (x + radius * vx, y + radius * vy, z + radius * vz)
                for vx, vy, vz in marker
            )
            group = {
                "Postulate": "Postulates",
                "Concept": "Concepts",
                "Lemma": "Lemmas",
                "Theorem": "Theorems",
            }[node["kind"]]
            faces_by_group[group].extend(
                "f " + " ".join(str(base + face_index - 1) for face_index in face) + "\n"
                for face in triangles
            )
        edge_lines: list[str] = []
        for source, target in self.ladder_edges:
            start, end = positions[source], positions[target]
            base = len(vertices) + 1
            vertices.extend([start, end])
            edge_lines.append(f"l {base} {base + 1}\n")
        with path.open("w", encoding="utf-8") as destination:
            destination.write("# Theory knowledge ladder; Z is proportional to proof depth\n")
            for node in self.ladder_nodes:
                destination.write(
                    f"# node {node['id']} kind={node['kind']} depth={node['depth']} "
                    f"label={node['label']}\n"
                )
            for vertex in vertices:
                destination.write("v {:.6f} {:.6f} {:.6f}\n".format(*vertex))
            for group, faces in faces_by_group.items():
                if faces:
                    destination.write(f"g {group}\n")
                    destination.writelines(faces)
            if edge_lines:
                destination.write("g Ladder_edges\n")
                destination.writelines(edge_lines)
        return path

    def explore(self, domain: str = "group_theory", cycles: int = 25) -> dict[str, Any]:
        """Explore up to ``cycles`` candidate theorems from only the chosen postulates."""
        if cycles < 0:
            raise ValueError("cycles must be non-negative.")
        pack = self._pack(domain)
        postulates = self._postulates(domain)
        permitted_names = [postulate.name for postulate in postulates]
        self.ladder_nodes = []
        self.ladder_edges = []
        self.invented_concepts = []

        postulate_nodes: list[int] = []
        for name, statement in pack["postulates"]:
            axiom_id = self.brain.add_knowledge_node(
                f"{domain}: {name}",
                "Axiom",
                confidence=1.0,
                definition=statement,
            )
            postulate_nodes.append(
                self._add_ladder_node(statement, "Postulate", 0, brain_id=axiom_id)
            )

        lemma_rules = self._domain_lemmas(domain, postulates)
        rules = self._rewrite_rules(postulates, lemma_rules)
        self.invent_concepts(domain, rules)
        discovered: list[dict[str, Any]] = []
        tried: set[str] = set()
        max_cycles = min(cycles, 100)

        for _ in range(max_cycles):
            candidates = self._candidate_theorems(domain, rules, cycles)
            candidate = next(
                (
                    item for item in candidates
                    if f"{_term_text(item[0])} = {_term_text(item[1])}" not in tried
                ),
                None,
            )
            if candidate is None:
                break
            lhs, rhs, path, interestingness = candidate
            statement = f"{_term_text(lhs)} = {_term_text(rhs)}"
            tried.add(statement)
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
            validators = [
                (lambda rewrite=rewrite: self._validate_rewrite(rewrite))
                for rewrite in path
            ]
            proof = self.proof_engine.record_verified_derivation(
                statement,
                proof_steps,
                domain=domain,
                postulates=permitted_names,
                depth=max(
                    len(path),
                    1 + max((rule.depth for rule in lemma_rules), default=0),
                ),
                validators=validators,
            )
            if not proof["proven"]:
                continue

            proof_depth = len(path)
            theorem_node_id = self.brain.add_knowledge_node(
                f"Theorem: {domain}: {statement}",
                "Theorem",
                confidence=1.0,
                related_to=[
                    self.ladder_nodes[index]["brain_id"]
                    for index in postulate_nodes
                    if self.ladder_nodes[index].get("brain_id")
                ],
                definition=(
                    f"Derived only from {', '.join(permitted_names)}; "
                    f"proof depth {proof_depth}; interestingness {interestingness:.3f}."
                ),
            )
            parent = postulate_nodes[0] if postulate_nodes else None
            ladder_id = self._add_ladder_node(
                statement, "Theorem" if proof_depth > 2 else "Lemma",
                proof_depth, parent, theorem_node_id,
            )
            for index in postulate_nodes[1:]:
                self.ladder_edges.append((index, ladder_id))
            for prior in discovered:
                if prior["depth"] < proof_depth:
                    self.ladder_edges.append((prior["ladder_id"], ladder_id))

            proof["depth"] = proof_depth
            proof["postulates"] = permitted_names
            proof["domain"] = domain
            proof["proof_kind"] = "equational_rewrite"
            proof["rewrite_path"] = proof_steps
            proof["symbols"] = sorted(_variables(lhs) | _variables(rhs))
            self.lemma_bank.add(statement, proof)
            new_rule = RewriteRule(
                f"lemma:{statement}",
                statement,
                lhs,
                rhs,
                frozenset(_variables(lhs) | _variables(rhs)),
                "lemma",
                proof_depth,
            )
            lemma_rules.append(new_rule)
            rules.append(new_rule)
            entry = {
                "statement": statement,
                "depth": proof_depth,
                "interestingness": interestingness,
                "steps": proof_steps,
                "postulates": permitted_names,
                "ladder_id": ladder_id,
            }
            discovered.append(entry)
            self._log_discovery(domain, entry)
            self.invent_concepts(domain, rules)

        ladder_path = self._export_ladder(
            self.snapshot_dir / "theory_ladder.obj", postulate_nodes
        )
        self.snapshot_dir.mkdir(parents=True, exist_ok=True)
        self.brain.save_state(self.snapshot_dir / "brain_state.json")
        export_brain_to_obj(self.brain, self.snapshot_dir / "brain_state.obj")
        return {
            "domain": domain,
            "postulates": permitted_names,
            "invented_concepts": list(dict.fromkeys(self.invented_concepts)),
            "theorems": discovered,
            "cycles_run": len(tried),
            "ladder": str(ladder_path),
        }

    def _log_discovery(self, domain: str, entry: dict[str, Any]) -> None:
        path = self.snapshot_dir / "discovered_theorems.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text("# Discovered Theorems\n\n", encoding="utf-8")
        with path.open("a", encoding="utf-8") as log:
            log.write(
                f"## {domain}: {entry['statement']}\n\n"
                f"- Proven from postulates: {', '.join(entry['postulates'])}\n"
                f"- Rewrite depth: {entry['depth']}\n"
                f"- Interestingness: {entry['interestingness']:.3f}\n"
            )
            for index, step in enumerate(entry["steps"], 1):
                log.write(
                    f"- Step {index}: `{step['before']}` "
                    f"via `{step['rule']}` -> `{step['after']}`\n"
                )
            log.write("\n")


__all__ = ["AXIOM_PACKS", "Postulate", "TheoryExplorer"]
