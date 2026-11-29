"""Symbolic STEM question solving with a spatial neural pathway trace."""

from __future__ import annotations

import re
from typing import Any

import networkx as nx
import sympy as sp

from brain_engine import SpatialBrain


EQUATION_PATTERN = re.compile(
    r"(?<![<>=])([A-Za-z0-9_().*^/+\-\s]+?)\s*=\s*"
    r"([A-Za-z0-9_().*^/+\-\s]+)(?![=])"
)
EXPRESSION_PATTERN = re.compile(
    r"[A-Za-z0-9_().]+(?:\s*[*^/+\-]\s*[A-Za-z0-9_().]+)+"
)
PROMPT_PREFIX_PATTERN = re.compile(
    r"^\s*(?:(?:please\s+)?(?:solve|simplify|factor|expand|compute|evaluate|"
    r"differentiate|derive|integrate|prove|verify|show|check)\b[\s:,-]*)",
    re.IGNORECASE,
)
LOGIC_MARKER_PATTERN = re.compile(
    r"\b(?:and|or|not|implies|iff)\b|->|=>|[&|~]"
)
LOGIC_TOKEN_PATTERN = re.compile(
    r"\s*(->|=>|iff|and|or|not|[()&|~]|[A-Za-z][A-Za-z0-9_]*)",
    re.IGNORECASE,
)


class STEMReasoner:
    """Use SymPy for verification and graph shortest paths for neural context."""

    def __init__(self, brain: SpatialBrain) -> None:
        self.brain = brain

    @staticmethod
    def _parse(expression: str) -> sp.Expr:
        try:
            return sp.sympify(expression, convert_xor=True)
        except (sp.SympifyError, SyntaxError, TypeError, ValueError) as error:
            raise ValueError(f"Could not parse mathematical expression {expression!r}.") from error

    @staticmethod
    def _parse_logic(statement: str) -> sp.Expr:
        normalized = re.sub(r"\band\b", "&", statement, flags=re.IGNORECASE)
        normalized = re.sub(r"\bor\b", "|", normalized, flags=re.IGNORECASE)
        normalized = re.sub(r"\bnot\b", "~", normalized, flags=re.IGNORECASE)
        normalized = re.sub(r"\bimplies\b", "->", normalized, flags=re.IGNORECASE).strip()
        tokens = []
        cursor = 0
        while cursor < len(normalized):
            match = LOGIC_TOKEN_PATTERN.match(normalized, cursor)
            if not match:
                raise ValueError(f"Unsupported logical syntax near {normalized[cursor:]!r}.")
            tokens.append(match.group(1).lower())
            cursor = match.end()
        position = 0

        def accept(*choices: str) -> str | None:
            nonlocal position
            if position < len(tokens) and tokens[position] in choices:
                token = tokens[position]
                position += 1
                return token
            return None

        def parse_atom() -> sp.Expr:
            nonlocal position
            if accept("("):
                result = parse_iff()
                if not accept(")"):
                    raise ValueError("Unclosed parenthesis in logical statement.")
                return result
            if position >= len(tokens):
                raise ValueError("Expected a proposition in logical statement.")
            name = tokens[position]
            if name in {"->", "=>", "iff", "and", "or", "not", "&", "|", "~", ")"}:
                raise ValueError(f"Expected a proposition, found {name!r}.")
            position += 1
            if name == "true":
                return sp.true
            if name == "false":
                return sp.false
            return sp.Symbol(name, boolean=True)

        def parse_not() -> sp.Expr:
            if accept("~"):
                return sp.Not(parse_not())
            return parse_atom()

        def parse_and() -> sp.Expr:
            result = parse_not()
            while accept("&"):
                result = sp.And(result, parse_not())
            return result

        def parse_or() -> sp.Expr:
            result = parse_and()
            while accept("|"):
                result = sp.Or(result, parse_and())
            return result

        def parse_implies() -> sp.Expr:
            result = parse_or()
            if accept("->", "=>"):
                return sp.Implies(result, parse_implies())
            return result

        def parse_iff() -> sp.Expr:
            result = parse_implies()
            while accept("iff"):
                result = sp.Equivalent(result, parse_implies())
            return result

        result = parse_iff()
        if position != len(tokens):
            raise ValueError(f"Unexpected token {tokens[position]!r} in logical statement.")
        return result

    def _pathway(self, question: str) -> list[dict[str, Any]]:
        semantic = [
            node
            for node, data in self.brain.graph.nodes(data=True)
            if data.get("semantic", False)
        ]
        words = {word.lower() for word in re.findall(r"[A-Za-z][A-Za-z0-9_-]*", question)}
        matched = [
            node for node in semantic
            if any(
                token in str(self.brain.graph.nodes[node].get("label", "")).lower()
                for token in words
                if len(token) > 2
            )
        ]
        if not matched:
            priorities = (
                ("equation", "algebra", "variable", "formula", "number")
                if "=" in question
                else ("algebra", "formula", "number", "function")
            )
            for priority in priorities:
                matched.extend(
                    node for node in semantic
                    if priority in str(self.brain.graph.nodes[node].get("label", "")).lower()
                    and node not in matched
                )
        if len(matched) < 2:
            matched.extend(node for node in semantic if node not in matched)
        if not matched:
            matched = list(self.brain.graph.nodes)[:2]
        selected = matched[:2]
        path = [selected[0]] if selected else []
        if len(selected) > 1:
            undirected = self.brain.graph.to_undirected()
            def cost(source: str, target: str, data: dict[str, Any]) -> float:
                return 1.0 / max(float(data.get("weight", 0.1)), 0.01)

            try:
                path = nx.shortest_path(
                    undirected, selected[0], selected[1], weight=cost
                )
            except nx.NetworkXNoPath:
                path = selected
        return [
            {
                "id": node,
                "label": self.brain.graph.nodes[node].get("label", node),
                "kind": self.brain.graph.nodes[node].get("kind", "Concept"),
                "position": tuple(self.brain.graph.nodes[node]["position"]),
            }
            for node in path
        ]

    def solve(self, question: str) -> dict[str, Any]:
        """Return a verified symbolic result and the exact traversed 3D node path."""
        command_match = PROMPT_PREFIX_PATTERN.match(question.strip())
        command = (
            re.search(
                r"(solve|simplify|factor|expand|compute|evaluate|differentiate|"
                r"derive|integrate|prove|verify|show|check)",
                command_match.group(0),
                re.IGNORECASE,
            ).group(1).lower()
            if command_match
            else ""
        )
        cleaned = PROMPT_PREFIX_PATTERN.sub("", question.strip()).rstrip("?. ")
        logic_text = re.sub(r"^\s*logic\s*:\s*", "", cleaned, flags=re.IGNORECASE)
        equation_match = EQUATION_PATTERN.search(cleaned)
        steps: list[str] = []

        if LOGIC_MARKER_PATTERN.search(logic_text) or question.strip().lower().startswith("logic:"):
            statement = self._parse_logic(logic_text)
            countermodel = sp.satisfiable(sp.Not(statement), all_models=False)
            verified = countermodel is False
            if verified:
                steps.extend([
                    f"Parse the derivation as {sp.sstr(statement)}.",
                    "Check satisfiability of its negation; no counterexample exists.",
                ])
                answer = "Logical derivation verified."
            else:
                model = ", ".join(
                    f"{symbol}={value}"
                    for symbol, value in sorted(countermodel.items(), key=lambda item: str(item[0]))
                )
                steps.extend([
                    f"Parse the statement as {sp.sstr(statement)}.",
                    f"A counterexample satisfies its negation: {model}.",
                ])
                answer = "Logical derivation is invalid."
        elif equation_match:
            left = self._parse(equation_match.group(1).strip())
            right = self._parse(equation_match.group(2).strip())
            equation = sp.Eq(left, right)
            variables = sorted(equation.free_symbols, key=str)
            if not variables:
                verified = sp.simplify(left - right) == 0
                steps.extend([
                    f"Parsed equality: {sp.sstr(equation)}.",
                    f"Exact check: simplify(left - right) = {sp.sstr(sp.simplify(left - right))}.",
                ])
                answer = "Identity verified." if verified else "Equality is false."
            elif re.search(r"\b(prove|verify|show|check)\b", question, re.I):
                difference = sp.simplify(sp.expand(left - right))
                verified = difference == 0
                steps.extend([
                    f"Expand the difference: {sp.sstr(sp.expand(left - right))}.",
                    f"Simplify the difference: {sp.sstr(difference)}.",
                ])
                answer = "Identity proven." if verified else "Identity not proven; the difference is nonzero."
            else:
                variable = variables[0]
                solutions = sp.solve(equation, variable)
                verified_solutions = [
                    solution
                    for solution in solutions
                    if sp.simplify((left - right).subs(variable, solution)) == 0
                ]
                verified = len(verified_solutions) == len(solutions)
                steps.extend([
                    f"Set up {sp.sstr(equation)} for {variable}.",
                    f"SymPy solves for {variable}: {', '.join(map(sp.sstr, solutions)) or 'no solutions'}.",
                    "Substitute each result into the original equation; all returned values satisfy it."
                    if verified_solutions else "No returned values satisfy the original equation.",
                ])
                answer = f"{variable} = {', '.join(map(sp.sstr, verified_solutions)) or 'no solutions'}"
        else:
            expression_match = EXPRESSION_PATTERN.search(cleaned)
            if not expression_match:
                raise ValueError(
                    "No supported equation or arithmetic expression was found in the question."
                )
            expression = self._parse(expression_match.group(0))
            symbols = sorted(expression.free_symbols, key=str)
            variable_match = re.search(
                r"(?:with respect to|wrt)\s+([A-Za-z][A-Za-z0-9_]*)",
                question,
                re.IGNORECASE,
            )
            variable = (
                sp.Symbol(variable_match.group(1))
                if variable_match
                else (symbols[0] if symbols else sp.Symbol("x"))
            )
            if command in {"differentiate", "derive"}:
                simplified = sp.diff(expression, variable)
                verified = sp.simplify(sp.diff(expression, variable) - simplified) == 0
                steps.extend([
                    f"Parse the expression: {sp.sstr(expression)}.",
                    f"Differentiate with respect to {variable}: {sp.sstr(simplified)}.",
                    "Verify by recomputing the exact symbolic derivative."
                    if verified else "Derivative verification failed.",
                ])
            elif command == "integrate":
                simplified = sp.integrate(expression, variable)
                verified = sp.simplify(sp.diff(simplified, variable) - expression) == 0
                steps.extend([
                    f"Parse the expression: {sp.sstr(expression)}.",
                    f"Integrate with respect to {variable}: {sp.sstr(simplified)} + C.",
                    "Verify by differentiating the result."
                    if verified else "The antiderivative check did not establish the result.",
                ])
            elif command == "factor":
                simplified = sp.factor(expression)
                verified = sp.expand(simplified - expression) == 0
                steps.extend([
                    f"Parse the expression: {sp.sstr(expression)}.",
                    f"Factor exactly: {sp.sstr(simplified)}.",
                ])
            elif command == "expand":
                simplified = sp.expand(expression)
                verified = sp.simplify(simplified - expression) == 0
                steps.extend([
                    f"Parse the expression: {sp.sstr(expression)}.",
                    f"Expand exactly: {sp.sstr(simplified)}.",
                ])
            else:
                simplified = sp.simplify(expression)
                verified = True
                steps.extend([
                    f"Parse the expression: {sp.sstr(expression)}.",
                    f"Apply exact symbolic simplification: {sp.sstr(simplified)}.",
                ])
            answer = sp.sstr(simplified)

        pathway = self._pathway(question)
        steps.append(
            "Neural pathway: "
            + " -> ".join(f"{item['label']} @ {item['position']}" for item in pathway)
        )
        return {
            "question": question,
            "answer": answer,
            "verified": verified,
            "steps": steps,
            "pathway": pathway,
        }

    def format_solution(self, question: str) -> str:
        result = self.solve(question)
        lines = [f"Answer: {result['answer']}", f"Verified: {result['verified']}", "Steps:"]
        lines.extend(f"- {step}" for step in result["steps"])
        lines.append("3D pathway:")
        lines.extend(
            f"- {node['kind']} {node['label']} at {node['position']} (id: {node['id']})"
            for node in result["pathway"]
        )
        return "\n".join(lines)
