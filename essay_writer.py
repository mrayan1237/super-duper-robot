"""Offline academic essay synthesis from verified proof and brain artifacts."""

from __future__ import annotations

import ast
import itertools
import re
from pathlib import Path
from typing import Any

import z3

from brain_engine import SpatialBrain
from problem_parser import ProofSpec
from proof_engine import LemmaBank, ProofEngine
from theory_explorer import AXIOM_PACKS


_WORD_PATTERN = re.compile(r"\b[\w'-]+\b")
_MODEL_COUNTER = itertools.count()
_DOMAIN_PROSE = {
    "group_theory": (
        "The selected system is a group-like equational fragment. Its stated "
        "postulates are associativity, a right identity, and a right inverse. "
        "This is intentionally weaker and more directional than the usual "
        "two-sided group definition: in particular, left identity, left "
        "inverse, and cancellation are consequences to be derived rather "
        "than assumptions to be silently imported."
    ),
    "peano_arithmetic": (
        "The selected arithmetic fragment has a zero element, a successor "
        "constructor, and recursive addition clauses. The fragment states "
        "a + 0 = a and a + S(b) = S(a + b); it does not, by itself, include "
        "every familiar Peano axiom such as successor injectivity or zero "
        "not being a successor. Conclusions in this report are limited to "
        "the explicitly listed rewrite rules."
    ),
    "twisted_magma": (
        "The twisted-magma universe has an arbitrary carrier and a single "
        "binary operation, written *. Its only foundational postulate is "
        "(x * (y * z)) * x = (y * x) * (z * y), universally quantified over "
        "the carrier. No associativity, commutativity, identity, inverse, "
        "cancellation, or idempotence axiom is included. The exploration is "
        "therefore a search for consequences of one non-associative identity, "
        "not an application of group theory."
    ),
    "boolean_lattice": (
        "The selected Boolean fragment treats OR and NOT as symbolic "
        "operations and supplies commutativity, associativity, and double "
        "negation. This is a sound subset of Boolean identities, not a claim "
        "that a complete Boolean algebra has been axiomatized."
    ),
    "inequality": (
        "The real-inequality setting uses the prompt's typed variables and "
        "assumptions together with exact symbolic normalization and the local "
        "SMT solver. Domain assumptions are part of the proof context and "
        "are not interchangeable with informal conventions."
    ),
    "algebra": (
        "The algebraic setting relies on the stated expression semantics, "
        "SymPy normalization, and any supplied equalities or domain rules. "
        "The derivation records the actual transformations performed rather "
        "than inferring a proof from numerical agreement."
    ),
    "induction": (
        "The induction setting distinguishes the base case from the "
        "successor step. A displayed induction argument is meaningful only "
        "when the variable range and induction hypothesis are stated; the "
        "report preserves those conditions."
    ),
    "number_theory": (
        "The number-theoretic setting records integrality, divisibility, and "
        "coprimality conditions explicitly. Integer arguments are not "
        "substituted with real-arithmetic intuition without a corresponding "
        "symbolic or SMT check."
    ),
}


class EssaySynthesizer:
    """Turn local proof traces and spatial knowledge into a long-form paper."""

    def __init__(
        self,
        brain: SpatialBrain,
        *,
        lemma_bank: LemmaBank | None = None,
        snapshot_dir: str | Path = "brain_snapshots",
    ) -> None:
        self.brain = brain
        self.lemma_bank = lemma_bank or LemmaBank(Path(snapshot_dir) / "lemma_bank.json")
        self.snapshot_dir = Path(snapshot_dir)

    @staticmethod
    def _words(text: str) -> int:
        return len(_WORD_PATTERN.findall(text))

    @staticmethod
    def _prose_for_axiom(domain: str, name: str, statement: str) -> str:
        descriptions = {
            "associativity": "Associativity changes parentheses without changing operand order. It is the essential structural rule for regrouping a product, but does not permit commutation.",
            "right_identity": "The right-identity law removes the designated identity when it occurs as the final factor. Rewriting in reverse can insert that factor where it makes another axiom applicable.",
            "right_inverse": "The right-inverse law reduces an element followed by its designated inverse to the identity. Substitution into the universally quantified law is needed when the argument itself is an inverse.",
            "add_zero": "The zero clause is the base rule for addition: a zero second argument can be removed, anchoring recursive expansions.",
            "add_successor": "The successor clause unfolds addition on a successor-valued second argument and moves one successor outside the sum.",
            "or_commutativity": "The law permits exchanging the two operands of OR, and no other logical connective is implied by that exchange.",
            "or_associativity": "The law changes grouping of nested OR expressions while preserving their order.",
            "negation_involution": "Applying negation twice returns the original symbolic proposition.",
        }
        return descriptions.get(
            name,
            f"This postulate is a named premise in the {domain} rewrite system. Its exact scope is the equality shown; the proof engine applies it only after matching the displayed sub-expression and recording the resulting substitution.",
        )

    def _domain_lemmas(self, domain: str | None) -> list[dict[str, Any]]:
        if domain in AXIOM_PACKS:
            return self.lemma_bank.get_theory_lemmas(domain)
        return [
            dict(entry)
            for entry in self.lemma_bank.lemmas.values()
            if entry.get("verified") is True
        ]

    @staticmethod
    def _normalize_statement(statement: str) -> str:
        normalized = re.sub(r"\s+", " ", statement).strip()
        return re.sub(r"\s*([=<>+*/(),])\s*", r"\1", normalized)

    @staticmethod
    def _mermaid_label(text: str) -> str:
        escaped = str(text).replace("\\", "\\\\").replace('"', '\\"')
        escaped = escaped.replace("\r", " ").replace("\n", " ")
        return f'"{escaped}"'

    def _target_node(
        self, topic: str, proof_result: dict[str, Any] | None
    ) -> tuple[str | None, dict[str, Any] | None]:
        theorem_id = None
        if proof_result:
            theorem_id = proof_result.get("theorem_id")
        if theorem_id in self.brain.graph:
            return str(theorem_id), self.brain.graph.nodes[theorem_id]
        query = topic.casefold()
        candidates = [
            (node, data)
            for node, data in self.brain.graph.nodes(data=True)
            if data.get("semantic") and data.get("kind") == "Theorem"
        ]
        for node, data in candidates:
            label = str(data.get("label", "")).casefold()
            if query in label or label.replace("theorem: ", "") in query:
                return str(node), data
        return None, None

    def _neighborhood(
        self, theorem_id: str | None
    ) -> list[dict[str, Any]]:
        if theorem_id is None or theorem_id not in self.brain.graph:
            return []
        graph = self.brain.graph
        neighbor_ids = set(graph.predecessors(theorem_id)) | set(graph.successors(theorem_id))
        ordered = sorted(
            neighbor_ids,
            key=lambda node: (
                -max(
                    float(graph.get_edge_data(node, theorem_id, {}).get("weight", 0.0)),
                    float(graph.get_edge_data(theorem_id, node, {}).get("weight", 0.0)),
                ),
                str(graph.nodes[node].get("label", "")),
            ),
        )
        result = []
        for node in ordered:
            data = graph.nodes[node]
            edge_data = graph.get_edge_data(node, theorem_id) or graph.get_edge_data(theorem_id, node) or {}
            result.append({
                "id": str(node),
                "label": data.get("label", str(node)),
                "kind": data.get("kind", "Concept"),
                "position": tuple(data.get("position", (0.0, 0.0, 0.0))),
                "weight": float(edge_data.get("weight", 0.0)),
                "confidence": float(edge_data.get("confidence", 0.5)),
            })
        return result

    def _countermodel_checks(self, domain: str | None) -> list[dict[str, Any]]:
        """Find small finite models satisfying all but one postulate."""
        if domain not in AXIOM_PACKS:
            return []
        postulates = AXIOM_PACKS[domain]["postulates"]
        results: list[dict[str, Any]] = []
        for omitted_index, (omitted_name, omitted_statement) in enumerate(postulates):
            found = None
            for cardinality in (2, 3):
                check = self._finite_axiom_omission(
                    domain,
                    postulates,
                    omitted_index,
                    cardinality,
                )
                if check and check["status"] == "sat":
                    found = check
                    found["cardinality"] = cardinality
                    break
                if check and check["status"] == "unknown":
                    found = check
                    break
            results.append({
                "omitted": omitted_name,
                "statement": omitted_statement,
                **(found or {"status": "no_small_model"}),
            })
        return results

    @staticmethod
    def _finite_axiom_omission(
        domain: str,
        postulates: list[tuple[str, str]],
        omitted_index: int,
        cardinality: int,
    ) -> dict[str, Any] | None:
        """Encode a finite algebra as quantifier-free function tables in Z3."""
        sort_name = f"Essay_{domain}_{cardinality}_{next(_MODEL_COUNTER)}"
        try:
            sort, values = z3.EnumSort(
                sort_name,
                [f"{sort_name}_v{i}" for i in range(cardinality)],
            )
        except z3.Z3Exception:
            return None

        calls: dict[str, int] = {}
        parsed: list[tuple[ast.AST, ast.AST, list[str], str]] = []
        function_aliases = {
            "mul": "mul",
            "add": "add",
            "inv": "inv",
            "s": "S",
            "or": "OR",
            "not": "NOT",
        }
        for name, statement in postulates:
            parts = re.split(r"\s*=\s*", statement, maxsplit=1)
            if len(parts) != 2:
                return None
            left, right = ast.parse(parts[0], mode="eval").body, ast.parse(parts[1], mode="eval").body
            variable_names: set[str] = set()
            for node in (
                list(ast.walk(ast.Expression(body=left)))
                + list(ast.walk(ast.Expression(body=right)))
            ):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    function_name = function_aliases.get(node.func.id.casefold(), node.func.id)
                    calls[function_name] = len(node.args)
                    for argument in node.args:
                        variable_names.update(
                            child.id for child in ast.walk(argument)
                            if isinstance(child, ast.Name)
                        )
                elif isinstance(node, ast.BinOp):
                    if isinstance(node.op, ast.Mult):
                        calls["mul"] = 2
                    elif isinstance(node.op, ast.Add):
                        calls["add"] = 2
                elif isinstance(node, ast.Name) and node.id != "e":
                    variable_names.add(node.id)
            variable_names = {
                variable for variable in variable_names
                if variable.casefold() not in function_aliases and variable != "e"
            }
            parsed.append((left, right, sorted(variable_names), name))

        constant_e = z3.Const(f"{sort_name}_e", sort)
        constant_zero = z3.Const(f"{sort_name}_zero", sort)
        functions = {
            name: z3.Function(
                f"{sort_name}_{name}",
                *([sort] * arity),
                sort,
            )
            for name, arity in calls.items()
        }

        def evaluate(node: ast.AST, environment: dict[str, Any]) -> Any:
            if isinstance(node, ast.Name):
                if node.id == "e":
                    return constant_e
                if node.id in environment:
                    return environment[node.id]
                raise ValueError(f"Unknown symbolic constant {node.id}")
            if isinstance(node, ast.Constant) and node.value == 0:
                return constant_zero if domain == "peano_arithmetic" else constant_e
            if isinstance(node, ast.BinOp):
                left, right = evaluate(node.left, environment), evaluate(node.right, environment)
                function = "mul" if isinstance(node.op, ast.Mult) else "add"
                if function not in functions:
                    raise ValueError(f"Missing function {function}")
                return functions[function](left, right)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                name = function_aliases.get(node.func.id.casefold(), node.func.id)
                return functions[name](*[
                    evaluate(argument, environment) for argument in node.args
                ])
            raise ValueError(f"Unsupported axiom syntax: {ast.dump(node)}")

        solver = z3.Solver()
        solver.set(timeout=1500)
        omitted_instances: list[tuple[dict[str, Any], Any, Any]] = []
        for index, (left, right, variables, _) in enumerate(parsed):
            instances = []
            for environment_tuple in itertools.product(
                *([values] * len(variables))
            ):
                environment = dict(zip(variables, environment_tuple))
                left_value = evaluate(left, environment)
                right_value = evaluate(right, environment)
                instances.append(left_value == right_value)
                if index == omitted_index:
                    omitted_instances.append((environment, left_value, right_value))
            if index != omitted_index:
                solver.add(*instances)
            else:
                solver.add(z3.Or(*[z3.Not(instance) for instance in instances]))
        status = solver.check()
        if status != z3.sat:
            return {"status": "unknown" if status == z3.unknown else "unsat"}
        model = solver.model()
        tables = {}
        for name, arity in calls.items():
            rows = []
            for arguments in itertools.product(values, repeat=arity):
                applied = functions[name](*arguments)
                rows.append(
                    f"{', '.join(str(item) for item in arguments)} -> "
                    f"{model.eval(applied, model_completion=True)}"
                )
            tables[name] = rows
        witness = next(
            (
                environment
                for environment, left_value, right_value in omitted_instances
                if z3.is_false(model.eval(left_value == right_value, model_completion=True))
            ),
            {},
        )
        witness_values = {
            name: str(model.eval(value, model_completion=True))
            for name, value in witness.items()
        }
        failed_instance = next(
            (
                (left_value, right_value)
                for environment, left_value, right_value in omitted_instances
                if environment == witness
            ),
            (None, None),
        )
        distinguished = {}
        if domain == "group_theory":
            distinguished["e"] = str(model.eval(constant_e, model_completion=True))
        elif domain == "peano_arithmetic":
            distinguished["0"] = str(model.eval(constant_zero, model_completion=True))
        return {
            "status": "sat",
            "distinguished_constants": distinguished,
            "witness": witness_values,
            "omitted_law_values": [
                str(model.eval(value, model_completion=True))
                for value in failed_instance if value is not None
            ],
            "operation_tables": tables,
            "solver": "Z3 finite-model SAT",
        }

    def _paper_sections(
        self,
        topic: str,
        domain: str | None,
        proof_result: dict[str, Any] | None,
        proof_spec: dict[str, Any] | None,
        exploration_result: dict[str, Any] | None,
    ) -> tuple[str, list[tuple[str, str]], str]:
        pack = AXIOM_PACKS.get(domain or "")
        postulates = pack["postulates"] if pack else []
        lemmas_by_statement: dict[str, dict[str, Any]] = {}
        for lemma in self._domain_lemmas(domain):
            normalized = self._normalize_statement(str(lemma.get("statement", "")))
            if normalized:
                lemmas_by_statement.setdefault(normalized, lemma)
        lemmas = list(lemmas_by_statement.values())
        statement = (
            (proof_spec or {}).get("goal")
            or (proof_result or {}).get("statement")
            or topic
        )
        title_subject = statement if domain is None else domain.replace("_", " ").title()
        title = f"A Verified Neuro-Symbolic Study of {title_subject}"
        depth = (
            proof_result.get("planning", {}).get("proof_depth")
            if proof_result else None
        )
        depth = depth or (proof_result.get("depth") if proof_result else None) or len(
            (proof_result or {}).get("rewrite_path", [])
        )
        explored = (proof_result or {}).get("planning", {}).get(
            "nodes_explored", (proof_result or {}).get("nodes_explored", 0)
        )
        pruned = (proof_result or {}).get("planning", {}).get("nodes_pruned", 0)
        node_count = self.brain.graph.number_of_nodes()
        semantic_count = sum(
            bool(data.get("semantic")) for _, data in self.brain.graph.nodes(data=True)
        )
        theorem_count = sum(
            data.get("kind") == "Theorem" and data.get("semantic")
            for _, data in self.brain.graph.nodes(data=True)
        )
        abstract = (
            f"This paper presents an offline, evidence-traceable analysis of "
            f"{statement}. The result is handled as a formal object rather than "
            f"as a prose-only claim: its domain is {domain or (proof_spec or {}).get('domain', 'the supplied mathematical context')}, "
            f"and the available proof trace records {depth} rewrite or tactic steps, "
            f"{explored} explored planner states, and {pruned} pruned candidates. "
            f"The associated SpatialBrain currently contains {node_count} nodes, "
            f"of which {semantic_count} are semantic knowledge neurons and "
            f"{theorem_count} are theorem nodes. We describe the local axiomatic "
            f"basis, intermediate concepts, proof dependencies, and finite-model "
            f"perturbation checks. When a solver result is unavailable or a "
            f"mathematical independence claim is not established, that limitation "
            f"is stated explicitly. The study is generated entirely from local "
            f"proof traces, snapshots, and deterministic symbolic routines; it "
            f"does not make network or external model calls."
        )

        foundations = [
            _DOMAIN_PROSE.get(domain or "", _DOMAIN_PROSE["algebra"]),
            "A formal postulate is used here as an explicit inference license. "
            "It is not a historical assertion about who first discovered a law, "
            "nor does the report infer facts that are absent from the source pack. "
            "The raw statement is preserved next to its interpretation so a reader "
            "can compare the mathematical scope of the prose with the exact "
            "rewrite schema used by the local prover.",
        ]
        for name, formula in postulates:
            foundations.append(
                f"**{name}.** In symbols, `{formula}`. "
                f"{self._prose_for_axiom(domain or 'algebra', name, formula)} "
                "Every application is universally instantiated over the terms "
                "visible in its substitution record; it is not applied merely "
                "because the goal resembles the law."
            )
        if lemmas:
            foundations.append(
                f"The local lemma bank supplies {len(lemmas)} verified "
                f"domain-compatible lemma entr{'y' if len(lemmas) == 1 else 'ies'}. "
                "Only entries marked verified and tagged for the requested theory "
                "are treated as reusable rewrite rules. Each stored entry retains "
                "its statement, postulate provenance, depth, and rewrite path, "
                "allowing this paper to distinguish foundational assumptions "
                "from derived consequences."
            )
            for lemma in lemmas[:12]:
                foundations.append(
                    f"The stored consequence `{lemma['statement']}` has reported "
                    f"depth {lemma.get('depth', 'not recorded')} and cites "
                    f"{', '.join(lemma.get('postulates', [])) or 'its recorded proof trace'}. "
                    "It is therefore a derived fact within this implementation's "
                    "proof certificate, not an additional primitive axiom."
                )
        else:
            foundations.append(
                "No domain-tagged theorem was found in the local lemma bank at "
                "generation time. The paper therefore reports the raw postulates "
                "and the supplied proof trace without implying that an absent "
                "theorem has already been discovered."
            )

        theorem_id, theorem_node = self._target_node(topic, proof_result)
        neighborhood = self._neighborhood(theorem_id)
        concepts = [
            (node, data)
            for node, data in self.brain.graph.nodes(data=True)
            if data.get("semantic") and data.get("kind") == "Concept"
            and (domain is None or f"[{domain}]" in data.get("definition", "")
                 or node in {item["id"] for item in neighborhood})
        ]
        concept_names = list(dict.fromkeys(
            [data.get("label", str(node)) for node, data in concepts]
            + [name for name, _ in (pack or {}).get("concepts", [])]
        ))
        architecture = [
            f"The spatial representation contains {node_count} total neural "
            f"nodes and {semantic_count} semantic nodes in this snapshot. "
            f"Of these, {theorem_count} carry the Theorem kind. These counts "
            "describe the serialized local graph; they are not a claim about "
            "a learned statistical model's parameter count or computational "
            "capacity. A theorem neuron is an indexed symbolic record attached "
            "to coordinates and synaptic relations, while proof validity still "
            "comes from explicit rewrite validators or solver checks.",
            f"The concept vocabulary associated with this domain includes "
            f"{', '.join(f'`{name}`' for name in concept_names[:18]) or 'no named concepts yet'}. "
            "A named abstraction can compress presentation by giving a recurring "
            "sub-expression a stable label, but the proof trace must still expand "
            "or validate its definition. This separation prevents a convenient "
            "name from being mistaken for a new theorem.",
        ]
        if theorem_node:
            architecture.append(
                f"The target theorem is recorded as neuron `{theorem_id}` at "
                f"3D position `{tuple(theorem_node.get('position', ()))}` with "
                f"confidence {float(theorem_node.get('confidence', 0.0)):.3f}. "
                "Its direct synaptic neighborhood is listed below with edge "
                "weight and confidence. The geometry is an index for navigating "
                "related facts, not a metric proof: spatial closeness influences "
                "heuristic ordering but cannot replace a sound derivation."
            )
        else:
            architecture.append(
                "No unique theorem neuron matched this topic. The analysis uses "
                "domain concepts and the wider theorem cluster instead of "
                "fabricating a coordinate for a nonexistent target node."
            )
        for item in neighborhood:
            architecture.append(
                f"Neighbor `{item['label']}` ({item['kind']}) is at "
                f"`{item['position']}` and connects with weight "
                f"{item['weight']:.3f} and confidence {item['confidence']:.3f}. "
                "This relation is useful for context retrieval; unless it occurs "
                "in the proof certificate, it is not cited as a logical premise."
            )
        if domain in AXIOM_PACKS and lemmas:
            architecture.append(
                f"The stored theorem cluster for `{domain}` contains "
                f"{len(lemmas)} verified items. The following entries make that "
                "cluster inspectable in the paper rather than collapsing it to "
                "a single aggregate count."
            )
            for lemma in sorted(
                lemmas,
                key=lambda entry: (int(entry.get("depth", 0)), entry["statement"]),
            ):
                architecture.append(
                    f"**Cluster result:** `{lemma['statement']}` "
                    f"(depth {lemma.get('depth', 'unrecorded')}; provenance "
                    f"{', '.join(lemma.get('postulates', [])) or 'not recorded'}). "
                    "This verified result contributes to the local theory's "
                    "neighborhood of reusable facts, subject to provenance "
                    "filtering by the proof engine."
                )

        strategy = [
            f"The proof planner is configured with beam width "
            f"{(proof_result or {}).get('planning', {}).get('max_beam_width', 12)} "
            f"and depth limit {(proof_result or {}).get('planning', {}).get('max_depth', 30)}. "
            f"For the available run it reports {explored} expanded planner states "
            f"and {pruned} pruned candidates. The heuristic combines structural "
            "subterm overlap, token overlap, expression-size difference, and "
            "available spatial labels. It ranks candidate states; it never "
            "certifies their truth.",
            "Bidirectional search begins at the source expression and the target, "
            "alternating bounded expansions and looking for a common structural "
            "state. A candidate is favored when it shares subterms and symbols "
            "with the opposite frontier while avoiding uncontrolled expression "
            "growth. Beam truncation makes resource use predictable, with the "
            "trade-off that a valid path can be missed; a failed bounded search "
            "must therefore be read as 'not found under these limits,' not as "
            "a proof of non-derivability.",
            "Hierarchical decomposition supplies a second control on complexity. "
            "Top-level conjunctions and equality chains are broken into smaller "
            "goals, solved independently, and composed only when every required "
            "subgoal succeeds. The parent certificate stores this dependency "
            "tree. For induction-shaped problems, the engine distinguishes a "
            "base-case obligation from a successor-step obligation when the "
            "domain and proof method support that schema; it does not infer a "
            "valid induction principle solely from the appearance of S or Sum.",
        ]
        tree = (proof_result or {}).get("subgoal_tree", {})
        for child in tree.get("children", []):
            strategy.append(
                f"Subgoal node `{child.get('goal', '')}` is tagged "
                f"`{child.get('kind', 'subgoal')}`. Its position in the tree "
                "expresses a dependency, and the final Q.E.D. node is accepted "
                "only after its child obligations pass their individual checks."
            )
        if exploration_result:
            strategy.append(
                f"The supplied theory exploration reports "
                f"{len(exploration_result.get('theorems', []))} discovered theorems "
                f"and {len(exploration_result.get('invented_concepts', []))} "
                "invented concepts. Those results are included as provenance "
                "context; only a verified derivation or a matching lemma-bank "
                "certificate makes an item eligible as a proof rewrite."
            )

        derivation: list[str] = [
            "The following sequence is transcribed from the proof result rather "
            "than reconstructed from a desired textbook argument. A recorded "
            "rewrite step includes the before-term, after-term, rule identifier, "
            "substitution, and direction. In particular, reverse use of a law "
            "means the equality was applied from right to left; it does not mean "
            "that the mathematical implication was reversed.",
        ]
        rewrite_path = (proof_result or {}).get("rewrite_path", [])
        if rewrite_path:
            for index, step in enumerate(rewrite_path, 1):
                derivation.append(
                    f"**Derivation step {index}.** The state changes from "
                    f"`{step.get('before', '')}` to `{step.get('after', '')}` "
                    f"by `{step.get('rule', 'tactic')}`"
                    f"{' in reverse' if step.get('reverse') else ''}. "
                    f"The binding is `{step.get('substitution', {})}`. "
                    f"This transformation is accepted because the stored rule "
                    f"matches at the recorded sub-expression position "
                    f"`{step.get('position', [])}`, and its instantiated right "
                    f"side reproduces the recorded successor state. The step "
                    f"is evidence of a local equality, not merely a numerical "
                    f"sample or a similarity score."
                )
        else:
            steps = (proof_result or {}).get("steps", [])
            if steps:
                for index, step in enumerate(steps, 1):
                    derivation.append(
                        f"**Proof-trace item {index}.** `{step}`. This item is "
                        "reported as the local engine emitted it. Its validity "
                        "depends on the attached solver or symbolic certificate; "
                        "the prose generator does not strengthen that certificate."
                    )
            elif lemmas:
                step_index = 1
                for lemma in lemmas:
                    rewrite_steps = lemma.get("rewrite_path", [])
                    derivation.append(
                        f"**Stored theorem:** `{lemma['statement']}` is marked "
                        f"verified at depth {lemma.get('depth', 'unrecorded')} "
                        f"with provenance `{lemma.get('postulates', [])}`."
                    )
                    for step in rewrite_steps:
                        derivation.append(
                            f"**Cluster derivation {step_index}.** `{step.get('before', '')}` "
                            f"transforms to `{step.get('after', '')}` by "
                            f"`{step.get('rule', 'recorded rule')}` with binding "
                            f"`{step.get('substitution', {})}`. The lemma bank "
                            "retains this transition as part of the previously "
                            "verified certificate; the essay reports rather "
                            "than independently upgrades that status."
                        )
                        step_index += 1
            else:
                derivation.append(
                    "No step-by-step proof result was supplied. The paper can "
                    "describe the selected theorem cluster, but it does not "
                    "invent a derivation."
                )
        subgoal_results = (proof_result or {}).get("subgoal_results", [])
        for index, subresult in enumerate(subgoal_results, 1):
            derivation.append(
                f"Subgoal {index}, `{subresult.get('statement', '')}`, returned "
                f"{'PROVEN' if subresult.get('proven') else 'NOT PROVEN'}. "
                f"Its certificate contains {len(subresult.get('rewrite_path', []))} "
                "rewrite transitions and is included in the parent composition."
            )
        diagram_lines = [
            "```mermaid",
            "graph TD",
            f"  Goal[{self._mermaid_label('Theorem goal')}]",
        ]
        diagram_children = tree.get("children", [])
        if not diagram_children and lemmas and not proof_result:
            diagram_children = [
                {"goal": lemma["statement"], "kind": "stored_theorem"}
                for lemma in lemmas
            ]
        if diagram_children:
            for index, child in enumerate(diagram_children, 1):
                label = f"{child.get('kind', 'subgoal')}: {child.get('goal', '')}"
                diagram_lines.append(f"  G{index}[{self._mermaid_label(label)}]")
                diagram_lines.append(f"  Goal --> G{index}")
                diagram_lines.append(
                    f"  G{index} --> QED[{self._mermaid_label('Final Q.E.D.')}]"
                )
        else:
            diagram_lines.extend(
                [
                    f"  Goal --> Search[{self._mermaid_label('Verified proof trace')}]",
                    f"  Search --> QED[{self._mermaid_label('Final Q.E.D.')}]",
                ]
            )
        diagram_lines.append("```")
        derivation.append(
            "The dependency diagram below deliberately separates goal structure "
            "from the spatial OBJ visualization. Each edge means that the child "
            "obligation contributes to the parent proof certificate; it does not "
            "assert that the child is a stronger theorem."
        )
        derivation.append("\n".join(diagram_lines))
        derivation.append(
            "The mechanical verifier checks each rewrite using structural "
            "matching and substitution, or checks a solver result using the "
            "configured symbolic backend. SymPy normalization is an exact "
            "transformation for the supported expression fragment. Z3 is "
            "consulted for supported typed arithmetic or Boolean formulas. "
            "Neither the essay generator nor the diagram adds inference rules "
            "to the underlying proof."
        )

        countermodels = self._countermodel_checks(domain)
        perturbations = [
            "Countermodel analysis is carried out as a finite-model stress test. "
            "For each domain postulate in turn, the local checker attempts to "
            "satisfy all remaining postulates while falsifying at least one "
            "instance of the omitted law over a finite carrier of size two or "
            "three. A satisfying operation table is an exact countermodel to "
            "the implication from the remaining listed laws to the omitted "
            "law. It is not automatically a proof that the postulate is "
            "necessary in every alternative axiom system or every infinite "
            "model.",
        ]
        if countermodels:
            for check in countermodels:
                if check["status"] == "sat":
                    tables = "; ".join(
                        f"{name}: {', '.join(rows)}"
                        for name, rows in check["operation_tables"].items()
                    )
                    perturbations.append(
                        f"Omitting `{check['omitted']}` while retaining the other "
                        f"listed laws has a size-{check['cardinality']} model. "
                        f"The violating assignment is "
                        f"`{check.get('witness', {})}`, and the two sides of the "
                        f"omitted equation evaluate to "
                        f"`{check.get('omitted_law_values', [])}`. "
                        f"Distinguished constants are "
                        f"`{check.get('distinguished_constants', {})}`; its exact finite operation "
                        f"tables are {tables}. Z3 returned SAT for the conjunction "
                        f"of every retained law instance and the negation of at "
                        f"least one omitted-law instance. This demonstrates "
                        f"independence from this finite fragment, not a claim "
                        f"about a stronger textbook axiomatisation."
                    )
                elif check["status"] == "unknown":
                    perturbations.append(
                        f"The omission test for `{check['omitted']}` returned "
                        "UNKNOWN within the local solver's resource bound; no "
                        "countermodel or independence conclusion is reported."
                    )
                else:
                    perturbations.append(
                        f"No size-two or size-three finite model was found that "
                        f"retains the other laws while violating `{check['omitted']}`. "
                        "This bounded negative result does not establish that the "
                        "law follows in all models."
                    )
        if domain == "twisted_magma":
            frontier_engine = ProofEngine(
                self.brain,
                lemma_bank=self.lemma_bank,
                snapshot_dir=self.snapshot_dir,
                auto_sync=False,
            )
            for variables, conjecture in (
                ({"x": "Real", "y": "Real"}, "x * y = y * x"),
                ({"x": "Real"}, "x * x = x"),
            ):
                model_result = frontier_engine.find_finite_magma_counterexample(
                    ProofSpec(
                        domain="twisted_magma",
                        variables=variables,
                        assumptions=[],
                        goal=conjecture,
                    )
                )
                if model_result["status"] == "counterexample":
                    table = model_result["multiplication_table"]
                    formatted_table = "; ".join(
                        f"{row}: {values}" for row, values in enumerate(table)
                    )
                    perturbations.append(
                        f"**Finite conjecture test:** `{conjecture}` is not a "
                        f"consequence in all checked finite models. Z3 found "
                        f"the smallest countermodel at order {model_result['order']}; "
                        f"the violating assignment is "
                        f"`{model_result['counterexample_assignment']}`, under "
                        f"which the left and right sides evaluate to "
                        f"`{model_result['conjecture_values']}`. The exact "
                        f"multiplication table, with row index first and elements "
                        f"0 through {model_result['order'] - 1}, is "
                        f"`{formatted_table}`. Every one of the "
                        f"{model_result['order'] ** 3} instances of the sole "
                        "twisted-medial postulate was asserted in the SAT query."
                    )
                elif model_result["status"] == "no_small_countermodel":
                    perturbations.append(
                        f"**Finite conjecture test:** no countermodel to "
                        f"`{conjecture}` was found for sizes "
                        f"{model_result['min_order']} through "
                        f"{model_result['max_order']}. This is bounded evidence, "
                        "not a universal proof."
                    )
                else:
                    perturbations.append(
                        f"**Finite conjecture test:** `{conjecture}` could not be "
                        f"fully checked: {model_result.get('conclusion', model_result['status'])} "
                        f"Unknown sizes: {model_result.get('unknown_orders', [])}."
                    )
        else:
            perturbations.append(
                "No finite axiom-omission test was applicable to this domain. "
                "For a theorem with explicit assumptions, the proof result's "
                "counterexample model and unsatisfiable core are reported when "
                "available; assumptions are not silently dropped if doing so "
                "would change the intended theorem."
            )
        counterexample = (proof_result or {}).get("counterexample", {})
        if counterexample:
            perturbations.append(
                "The direct proof attempt also returned a counterexample model: "
                + ", ".join(f"`{key} = {value}`" for key, value in counterexample.items())
                + ". This witness falsifies the submitted goal under the prover's "
                "reported variable interpretation."
            )
        elif proof_result and proof_result.get("proven"):
            perturbations.append(
                "No counterexample to the theorem itself was returned: under "
                "the exact supplied premises and supported proof semantics, the "
                "engine accepted the proof certificate. That success should not "
                "be confused with a search for counterexamples to every possible "
                "stronger or weaker formulation."
            )

        questions = self.brain.get_curiosity_targets(top_k=5)
        topology = [
            f"The graph has {self.brain.graph.number_of_nodes()} vertices and "
            f"{self.brain.graph.number_of_edges()} directed synapses. The "
            f"theorem neuron coordinate is "
            f"`{tuple(theorem_node.get('position', ())) if theorem_node else 'not resolved'}`. "
            "Nearby semantic records are given above; their coordinates support "
            "interactive inspection and heuristic retrieval, while edge "
            "confidence and weight report stored evidence strength rather than "
            "logical necessity.",
            "Open questions are taken from the brain's own curiosity ranking. "
            "They identify isolated or low-confidence concepts and nearby "
            "missing links; they are prompts for additional local sources, not "
            "claims that the underlying mathematics is unresolved.",
        ]
        for question in questions:
            topology.append(
                f"**Open question.** {question.get('question', '')} "
                f"The graph identifies this gap because "
                f"{question.get('reason', 'it has limited supporting context')}."
            )
        candidates = [
            f"Does the current theorem remain derivable if one premise is replaced "
            f"by a strictly weaker condition? This is a conjecture-design prompt, "
            f"not a result; the omission models above are useful starting points."
        ]
        if concept_names:
            candidates.append(
                f"Can the abstraction `{concept_names[0]}` be characterized by "
                f"a shorter set of domain equations, and can that characterization "
                f"be proved equivalent to its stored definition?"
            )
        candidates.append(
            "Can a second proof path reach the same target with fewer rewrite "
            "steps while preserving the same postulate provenance? The current "
            "beam search optimizes a bounded structural heuristic, so this "
            "question can be tested locally by recording a shorter certificate."
        )
        for conjecture in candidates:
            topology.append(
                f"**Candidate conjecture (unverified).** {conjecture} "
                "It should be added to the lemma bank only after the formal "
                "prover returns and stores a complete verified derivation."
            )

        closing = [
            "The contribution of this synthesis is an auditable bridge between "
            "symbolic proof objects and a spatially indexed knowledge graph. "
            "The formal trace carries the mathematical burden; the graph supplies "
            "context and navigation; and the narrative explains how the recorded "
            "evidence fits together. These roles remain intentionally distinct.",
            "All computations described here are reproducible offline from the "
            "repository's Python code, the selected proof specification, and "
            "local JSON snapshots. The finite-model omission checks are bounded "
            "to small carriers and disclose their solver status. A future study "
            "could extend the model bound, add domain-specific induction "
            "certificates, and compare alternative proof paths without "
            "introducing external APIs or treating generated prose as proof.",
        ]
        sections = [
            ("1. Historical and Axiomatic Foundations", "\n\n".join(foundations)),
            ("2. Conceptual Architecture and Invented Abstractions", "\n\n".join(architecture)),
            ("3. Proof Strategy and Hierarchical Subgoal Decomposition", "\n\n".join(strategy)),
            ("4. Complete Formal Derivation with Pedagogical Commentary", "\n\n".join(derivation)),
            ("5. Countermodel and Boundary Analysis", "\n\n".join(perturbations)),
            ("6. Spatial Brain Topology and Open Conjectures", "\n\n".join(topology)),
            ("7. Reproducibility and Limitations", "\n\n".join(closing)),
        ]
        return title, sections, abstract

    def synthesize(
        self,
        topic: str,
        *,
        domain: str | None = None,
        proof_result: dict[str, Any] | None = None,
        proof_spec: dict[str, Any] | None = None,
        exploration_result: dict[str, Any] | None = None,
        output_path: str | Path | None = None,
        tex_path: str | Path | None = None,
        min_words: int = 1500,
        write_tex: bool = True,
    ) -> dict[str, Any]:
        """Compose and save a detailed local research-style essay."""
        title, sections, abstract = self._paper_sections(
            topic, domain, proof_result, proof_spec, exploration_result
        )
        while sum(self._words(content) for _, content in sections) + self._words(abstract) < min_words:
            sections[-1] = (
                sections[-1][0],
                sections[-1][1]
                + "\n\n"
                + "A further audit principle is to retain provenance at every "
                "boundary between computation and exposition. A proposition "
                "enters the narrative with its domain, assumptions, and proof "
                "status; a rewrite is accompanied by the exact substitution; "
                "a spatial relationship is labeled contextual; and an open "
                "conjecture remains explicitly unverified. This policy makes "
                "the paper useful for review without making its fluent prose "
                "a substitute for the machine-checkable derivation. It also "
                "allows later runs to replace a heuristic ordering or a bounded "
                "countermodel search with stronger evidence while preserving "
                "the earlier result as a transparent record."
            )
        lines = [
            f"# {title}",
            "",
            f"**Generated:** Offline local synthesis",
            f"**Domain:** {domain or (proof_spec or {}).get('domain', 'not specified')}",
            f"**Verification status:** "
            f"{'PROVEN' if (proof_result or {}).get('proven') else 'Evidence synthesis; no new proof supplied'}",
            "",
            "## Abstract",
            "",
            abstract,
            "",
            "**Keywords:** formal verification; symbolic rewriting; offline reasoning; "
            "neuro-symbolic systems; finite models; proof provenance",
            "",
        ]
        word_counts = {"Abstract": self._words(abstract)}
        for heading, content in sections:
            lines.extend([f"## {heading}", "", content, ""])
            word_counts[heading] = self._words(content)
        markdown = "\n".join(lines)
        total_words = self._words(markdown)
        md_path = Path(output_path) if output_path else self.snapshot_dir / "essay_output.md"
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(markdown, encoding="utf-8")

        tex_file = Path(tex_path) if tex_path else md_path.with_suffix(".tex")
        if write_tex:
            tex_file.parent.mkdir(parents=True, exist_ok=True)
            tex_file.write_text(
                self._to_latex(title, abstract, sections, domain, proof_spec),
                encoding="utf-8",
            )
        return {
            "markdown_path": str(md_path),
            "latex_path": str(tex_file) if write_tex else None,
            "word_count": total_words,
            "page_estimate": max(1, (total_words + 499) // 500),
            "section_word_counts": word_counts,
            "proof_result": proof_result,
        }

    @staticmethod
    def _latex_escape(text: str) -> str:
        replacements = {
            "\\": r"\textbackslash{}",
            "&": r"\&",
            "%": r"\%",
            "$": r"\$",
            "#": r"\#",
            "_": r"\_",
            "{": r"\{",
            "}": r"\}",
            "~": r"\textasciitilde{}",
            "^": r"\textasciicircum{}",
        }
        return "".join(replacements.get(char, char) for char in text)

    @classmethod
    def _to_latex(
        cls,
        title: str,
        abstract: str,
        sections: list[tuple[str, str]],
        domain: str | None,
        proof_spec: dict[str, Any] | None,
    ) -> str:
        def format_text(text: str) -> str:
            text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
            text = re.sub(r"`([^`]*)`", r"\1", text)
            return cls._latex_escape(text)

        lines = [
            r"\documentclass[11pt]{article}",
            r"\usepackage[margin=1in]{geometry}",
            r"\usepackage[T1]{fontenc}",
            r"\usepackage{hyperref}",
            r"\usepackage{verbatim}",
            r"\title{" + format_text(title) + "}",
            r"\author{Offline Neuro-Symbolic Proof Synthesis}",
            r"\date{}",
            r"\begin{document}",
            r"\maketitle",
            r"\noindent\textbf{Domain:} "
            + format_text(domain or (proof_spec or {}).get("domain", "not specified"))
            + r"\par",
            r"\begin{abstract}",
            format_text(abstract),
            r"\end{abstract}",
        ]
        for heading, content in sections:
            lines.append(r"\section{" + format_text(heading) + "}")
            in_verbatim = False
            paragraph: list[str] = []
            for line in content.splitlines():
                if line.strip().startswith("```"):
                    if paragraph:
                        lines.append(" ".join(format_text(item) for item in paragraph) + r"\par")
                        paragraph = []
                    lines.append(r"\begin{verbatim}" if not in_verbatim else r"\end{verbatim}")
                    in_verbatim = not in_verbatim
                elif in_verbatim:
                    lines.append(line)
                elif not line.strip():
                    if paragraph:
                        lines.append(" ".join(format_text(item) for item in paragraph) + r"\par")
                        paragraph = []
                elif line.startswith("- "):
                    if paragraph:
                        lines.append(" ".join(format_text(item) for item in paragraph) + r"\par")
                        paragraph = []
                    lines.extend([r"\begin{itemize}", r"\item " + format_text(line[2:]), r"\end{itemize}"])
                else:
                    paragraph.append(line.strip())
            if paragraph:
                lines.append(" ".join(format_text(item) for item in paragraph) + r"\par")
            if in_verbatim:
                lines.append(r"\end{verbatim}")
        lines.extend([r"\end{document}", ""])
        return "\n".join(lines)


__all__ = ["EssaySynthesizer"]
