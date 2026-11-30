"""Rule-based offline translation of prompts into a normalized ProofSpec."""

from __future__ import annotations

import ast
import re
from dataclasses import asdict, dataclass
from typing import Any

import sympy as sp


DOMAINS = {"algebra", "inequality", "boolean", "number_theory", "induction"}
VARIABLE_TYPES = {"Real", "Int", "Bool", "PosReal", "PosInt"}
MODES = {"prove", "unsat", "sat"}
FUNCTIONS: dict[str, Any] = {
    "sqrt": sp.sqrt,
    "abs": sp.Abs,
    "Abs": sp.Abs,
    "gcd": sp.gcd,
    "mod": sp.Mod,
    "Mod": sp.Mod,
    "floor": sp.floor,
    "ceiling": sp.ceiling,
    "Eq": lambda left, right: sp.Eq(left, right, evaluate=False),
    "Ne": lambda left, right: sp.Ne(left, right, evaluate=False),
    "Gt": lambda left, right: sp.Gt(left, right, evaluate=False),
    "Ge": lambda left, right: sp.Ge(left, right, evaluate=False),
    "Lt": lambda left, right: sp.Lt(left, right, evaluate=False),
    "Le": lambda left, right: sp.Le(left, right, evaluate=False),
    "And": sp.And,
    "Or": sp.Or,
    "Not": sp.Not,
    "Implies": sp.Implies,
    "Equivalent": sp.Equivalent,
    "Sum": sp.Sum,
}


@dataclass(frozen=True)
class ProofSpec:
    """Canonical representation of a quantifier-free problem and its assumptions."""

    domain: str
    variables: dict[str, str]
    assumptions: list[str]
    goal: str
    mode: str = "prove"

    def __post_init__(self) -> None:
        if self.domain not in DOMAINS and not re.fullmatch(
            r"[A-Za-z][A-Za-z0-9_]*", self.domain
        ):
            raise ValueError(f"Unsupported proof domain: {self.domain}")
        if self.mode not in MODES:
            raise ValueError(f"Unsupported proof mode: {self.mode}")
        invalid = {
            name: kind for name, kind in self.variables.items()
            if kind not in VARIABLE_TYPES
        }
        if invalid:
            raise ValueError(f"Unsupported variable types: {invalid}")
        if not self.goal.strip():
            raise ValueError("A ProofSpec goal cannot be empty.")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProofSpec:
        return cls(
            domain=str(data["domain"]),
            variables={str(key): str(value) for key, value in data["variables"].items()},
            assumptions=[str(item) for item in data["assumptions"]],
            goal=str(data["goal"]),
            mode=str(data.get("mode", "prove")),
        )
def _convert_ast(node: ast.AST, variables: dict[str, str]) -> Any:
    if isinstance(node, ast.Expression):
        return _convert_ast(node.body, variables)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool):
            return sp.true if node.value else sp.false
        if isinstance(node.value, (int, float)):
            return sp.Rational(str(node.value))
        raise ValueError("Only numeric and Boolean constants are supported.")
    if isinstance(node, ast.Name):
        if node.id == "True":
            return sp.true
        if node.id == "False":
            return sp.false
        if node.id in FUNCTIONS:
            return FUNCTIONS[node.id]
        return sp.Symbol(node.id, boolean=variables.get(node.id) == "Bool")
    if isinstance(node, ast.UnaryOp):
        operand = _convert_ast(node.operand, variables)
        if isinstance(node.op, ast.USub):
            return -operand
        if isinstance(node.op, ast.UAdd):
            return operand
        if isinstance(node.op, ast.Not):
            return sp.Not(operand)
        if isinstance(node.op, ast.Invert):
            return sp.Not(operand)
        raise ValueError("Unsupported unary operator.")
    if isinstance(node, ast.BinOp):
        left, right = _convert_ast(node.left, variables), _convert_ast(node.right, variables)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        if isinstance(node.op, ast.Pow):
            return left**right
        if isinstance(node.op, ast.Mod):
            return sp.Mod(left, right, evaluate=False)
        if isinstance(node.op, ast.BitAnd):
            return sp.And(left, right)
        if isinstance(node.op, ast.BitOr):
            return sp.Or(left, right)
        if isinstance(node.op, ast.RShift):
            return sp.Implies(left, right)
        if isinstance(node.op, ast.LShift):
            return sp.Implies(right, left)
        raise ValueError("Unsupported binary operator.")
    if isinstance(node, ast.BoolOp):
        values = [_convert_ast(value, variables) for value in node.values]
        if isinstance(node.op, ast.And):
            return sp.And(*values)
        if isinstance(node.op, ast.Or):
            return sp.Or(*values)
        raise ValueError("Unsupported logical connective.")
    if isinstance(node, ast.Tuple):
        return tuple(_convert_ast(value, variables) for value in node.elts)
    if isinstance(node, ast.Compare):
        left = _convert_ast(node.left, variables)
        relations = []
        for operation, comparator in zip(node.ops, node.comparators):
            right = _convert_ast(comparator, variables)
            if isinstance(operation, (ast.Eq, ast.Is)):
                if getattr(left, "is_Boolean", False) or getattr(right, "is_Boolean", False):
                    relation = sp.Equivalent(left, right)
                else:
                    relation = sp.Eq(left, right, evaluate=False)
            elif isinstance(operation, (ast.NotEq, ast.IsNot)):
                relation = sp.Not(sp.Eq(left, right, evaluate=False))
            elif isinstance(operation, ast.Gt):
                relation = sp.Gt(left, right, evaluate=False)
            elif isinstance(operation, ast.GtE):
                relation = sp.Ge(left, right, evaluate=False)
            elif isinstance(operation, ast.Lt):
                relation = sp.Lt(left, right, evaluate=False)
            elif isinstance(operation, ast.LtE):
                relation = sp.Le(left, right, evaluate=False)
            else:
                raise ValueError("Unsupported comparison.")
            relations.append(relation)
            left = right
        return relations[0] if len(relations) == 1 else sp.And(*relations)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        function = FUNCTIONS.get(node.func.id)
        if node.keywords:
            raise ValueError("Keyword arguments are not supported in expressions.")
        arguments = [_convert_ast(argument, variables) for argument in node.args]
        if function is not None:
            return function(*arguments)
        return sp.Function(node.func.id)(*arguments)
    raise ValueError(f"Unsupported syntax in goal: {type(node).__name__}.")


def _parse_expression(expression: str, variables: dict[str, str]) -> Any:
    normalized = expression.strip()
    normalized = re.sub(r"\bimplies\b(?!\s*\()", " >> ", normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"\biff\b(?!\s*\()", " == ", normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"\band\b(?!\s*\()", " and ", normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"\bor\b(?!\s*\()", " or ", normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"\bnot\b(?!\s*\()", " not ", normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"(?<![<>=!])=(?!=)", "==", normalized)
    normalized = normalized.replace("^", "**")
    normalized = normalized.strip()
    try:
        tree = ast.parse(normalized, mode="eval")
    except SyntaxError as error:
        raise ValueError(f"Could not parse mathematical goal: {expression!r}") from error
    return _convert_ast(tree, variables)


def _render(expression: Any) -> str:
    return sp.sstr(expression)


def _extract_variables(raw_prompt: str) -> tuple[dict[str, str], list[str], str]:
    variables: dict[str, str] = {}
    assumptions: list[str] = []
    prompt = raw_prompt

    declaration_patterns = [
        (r"\bboolean\s+variables?\s+(.+?)(?=\s*,?\s*(?:prove|show|verify|check|such that)\b|[.;:]|$)", "Bool"),
        (r"\bpositive\s+real(?:s)?\s+(.+?)(?=\s*,?\s*(?:prove|show|verify|check|such that)\b|[.;:]|$)", "PosReal"),
        (r"\bpositive\s+integer(?:s)?\s+(.+?)(?=\s*,?\s*(?:prove|show|verify|check|such that)\b|[.;:]|$)", "PosInt"),
        (r"\bpositive\s+int(?:s)?\s+(.+?)(?=\s*,?\s*(?:prove|show|verify|check|such that)\b|[.;:]|$)", "PosInt"),
        (r"\breal(?:s)?\s+(.+?)(?=\s*,?\s*(?:prove|show|verify|check|such that)\b|[.;:]|$)", "Real"),
        (r"\binteger(?:s)?\s+(.+?)(?=\s*,?\s*(?:prove|show|verify|check|such that)\b|[.;:]|$)", "Int"),
        (r"\bint(?:s)?\s+(.+?)(?=\s*,?\s*(?:prove|show|verify|check|such that)\b|[.;:]|$)", "Int"),
    ]
    for pattern, kind in declaration_patterns:
        match = re.search(pattern, prompt, flags=re.IGNORECASE)
        if not match:
            continue
        names = re.findall(r"[A-Za-z][A-Za-z0-9_]*", match.group(1))
        names = [
            name for name in names
            if name.lower() not in {"prove", "show", "verify", "check", "such", "that"}
        ]
        for name in names:
            variables[name] = kind
            if kind == "PosReal":
                assumptions.append(f"{name} > 0")
            elif kind == "PosInt":
                assumptions.append(f"{name} > 0")
        prompt = prompt[:match.start()] + " " + prompt[match.end():]

    typed_declarations = re.finditer(
        r"\b([A-Za-z][A-Za-z0-9_]*)\s*:\s*(positive\s+real|positive\s+integer|real|integer|int|bool|boolean)\b",
        prompt,
        flags=re.IGNORECASE,
    )
    replacements = []
    for match in typed_declarations:
        type_text = re.sub(r"\s+", " ", match.group(2).lower())
        kind = {
            "positive real": "PosReal",
            "positive integer": "PosInt",
            "real": "Real",
            "integer": "Int",
            "int": "Int",
            "bool": "Bool",
            "boolean": "Bool",
        }[type_text]
        variables[match.group(1)] = kind
        if kind in {"PosReal", "PosInt"}:
            assumptions.append(f"{match.group(1)} > 0")
        replacements.append((match.start(), match.end()))
    for start, end in reversed(replacements):
        prompt = prompt[:start] + " " + prompt[end:]

    lower_bound = re.search(
        r"\bfor\s+integers?\s+([A-Za-z][A-Za-z0-9_]*)\s*(>=|>|<=|<)\s*([-+]?\d+)",
        raw_prompt,
        flags=re.IGNORECASE,
    )
    if lower_bound:
        name, operator, value = lower_bound.groups()
        variables[name] = "Int"
        assumptions.append(f"{name} {operator} {value}")
        prompt = re.sub(re.escape(lower_bound.group(0)), " ", prompt, flags=re.IGNORECASE)

    return variables, assumptions, prompt


def parse_to_spec(raw_prompt: str) -> ProofSpec:
    """Translate a supported natural-language or mathematical prompt locally."""
    if not raw_prompt or not raw_prompt.strip():
        raise ValueError("Prompt must not be empty.")
    prompt = raw_prompt.strip()
    declared_domain: str | None = None
    header = re.match(
        r"^\s*For\s+(group\s+elements|Peano\s+numbers|magma\s+elements)\s+(.+?)\s*:\s*(.+)$",
        prompt,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if header:
        family, declaration, prompt = header.groups()
        declared_domain = (
            "group_theory"
            if family.lower().startswith("group")
            else "twisted_magma"
            if family.lower().startswith("magma")
            else "peano_arithmetic"
        )
        declaration = re.split(r"\bwith\b", declaration, maxsplit=1, flags=re.IGNORECASE)[0]
        declared_names = re.findall(r"[A-Za-z][A-Za-z0-9_]*", declaration)
        variables = {
            name: (
                "Int"
                if declared_domain == "peano_arithmetic"
                else "Real"
            )
            for name in declared_names
            if name.lower() not in {"and", "or"}
        }
        assumptions: list[str] = []
    else:
        variables, assumptions, prompt = _extract_variables(prompt)

    explicit_domain = re.match(
        r"^\s*In\s+domain\s+([A-Za-z][A-Za-z0-9_]*)\s*:\s*(.+)$",
        prompt,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if explicit_domain:
        declared_domain, prompt = explicit_domain.groups()
        declared_domain = declared_domain.lower()
    lowered = prompt.lower()

    mode = "prove"
    satisfiable_request = bool(re.search(
        r"\b(?:find|give|produce)\s+(?:a\s+)?(?:model|satisfying assignment)\b",
        lowered,
    ))
    unsat_request = bool(re.search(
        r"\bunsatisfiable\b|\bprove\s+unsat\b",
        lowered,
    ))
    counterexample_request = bool(re.search(
        r"\b(find|give|produce)\s+(?:a\s+)?counterexample\b", lowered
    ))
    if counterexample_request:
        mode = "sat"
        prompt = re.sub(
            r"\b(?:find|give|produce)\s+(?:a\s+)?counterexample\s+(?:to|for)\s+",
            "",
            prompt,
            flags=re.IGNORECASE,
        )
        lowered = prompt.lower()
    elif satisfiable_request:
        mode = "sat"
        prompt = re.sub(
            r"^\s*(?:find|give|produce)\s+(?:a\s+)?(?:model|satisfying assignment)\s+(?:for|to)\s+",
            "",
            prompt,
            flags=re.IGNORECASE,
        )
        prompt = re.sub(r"\s+(?:is|are)\s+satisfiable\s*[?.]?\s*$", "", prompt, flags=re.IGNORECASE)
        lowered = prompt.lower()
    elif unsat_request:
        mode = "unsat"
        prompt = re.sub(r"\s+(?:is|are)?\s*unsatisfiable\s*[?.]?\s*$", "", prompt, flags=re.IGNORECASE)
        prompt = re.sub(r"^\s*prove\s+unsat\s+", "", prompt, flags=re.IGNORECASE)
        lowered = prompt.lower()

    explicit_assumptions = re.search(
        r"\b(?:assuming|given|under the assumptions|where)\s+(.+?)(?:,?\s*(?:prove|show|verify|establish|demonstrate|check)\b|$)",
        prompt,
        flags=re.IGNORECASE,
    )
    goal_source = prompt
    if explicit_assumptions:
        assumptions_text = explicit_assumptions.group(1).strip(" .")
        goal_source = prompt[:explicit_assumptions.start()] + " " + prompt[explicit_assumptions.end():]
        for chunk in re.split(r"\s*(?:,|\band\b)\s*", assumptions_text, flags=re.IGNORECASE):
            chunk = chunk.strip(" .")
            if chunk:
                assumptions.append(chunk)

    # Remove instructions and conversational framing but keep logical structure.
    goal_source = re.sub(r"^\s*:\s*", "", goal_source)
    goal_source = re.sub(r"^\s*for\s*,?\s*", "", goal_source, flags=re.IGNORECASE)
    goal_source = re.sub(r"^\s*:\s*", "", goal_source)
    goal_source = re.sub(
        r"\bif\s+(.+?)\s*,?\s+then\s+",
        r"(\1) implies ",
        goal_source,
        flags=re.IGNORECASE,
    )
    goal_source = re.sub(
        r"\b([A-Za-z][A-Za-z0-9_]*)\s+is\s+(?:true|false)\b",
        lambda match: match.group(1) if match.group(0).lower().endswith("true") else f"not {match.group(1)}",
        goal_source,
        flags=re.IGNORECASE,
    )
    goal_source = re.sub(
        r"\b([A-Za-z][A-Za-z0-9_]*)\s+(?:are|becomes?)\s+true\b",
        r"\1",
        goal_source,
        flags=re.IGNORECASE,
    )
    goal_source = re.sub(
        r"^\s*(?:(?:please\s+)?(?:prove|show|verify|establish|demonstrate|check|"
        r"decide|determine|is it true that|is)\b\s*)",
        "",
        goal_source,
        flags=re.IGNORECASE,
    ).strip(" .?")
    goal_source = re.sub(r"^\s*that\s+", "", goal_source, flags=re.IGNORECASE)
    goal_source = re.sub(r"^\s*for all\s+[A-Za-z0-9_,\s]+\s*,\s*", "", goal_source, flags=re.IGNORECASE)
    goal_source = re.sub(
        r"^\s*(?:a\s+)?counterexample\s+(?:to|for)\s+",
        "",
        goal_source,
        flags=re.IGNORECASE,
    )
    goal_source = re.sub(
        r"\b([A-Za-z][A-Za-z0-9_]*)\s+is\s+(?:greater than or equal to|at least)\s+",
        r"\1 >= ",
        goal_source,
        flags=re.IGNORECASE,
    )
    goal_source = re.sub(
        r"\b([A-Za-z][A-Za-z0-9_]*)\s+is\s+(?:less than or equal to|at most)\s+",
        r"\1 <= ",
        goal_source,
        flags=re.IGNORECASE,
    )
    goal_source = re.sub(r"\bequals?\b", "==", goal_source, flags=re.IGNORECASE)
    goal_source = re.sub(
        r"\b(.+?)\s+is\s+divisible\s+by\s+(.+)$",
        r"(\1) % (\2) == 0",
        goal_source,
        flags=re.IGNORECASE,
    )
    goal_source = re.sub(
        r"\b([A-Za-z][A-Za-z0-9_]*)\s+is\s+(?:positive|greater than zero)\b",
        r"\1 > 0",
        goal_source,
        flags=re.IGNORECASE,
    )
    goal_source = re.sub(
        r"\b([A-Za-z][A-Za-z0-9_]*)\s+is\s+nonnegative\b",
        r"\1 >= 0",
        goal_source,
        flags=re.IGNORECASE,
    )

    boolean_prompt = bool(re.search(
        r"\bboolean\b|\bimplies\b|\biff\b|\band\b|\bor\b|\bnot\b|->|=>",
        goal_source,
        flags=re.IGNORECASE,
    ))
    if not variables:
        called_names = set(re.findall(
            r"\b([A-Za-z][A-Za-z0-9_]*)\s*(?=\()", goal_source
        ))
        for name in re.findall(r"\b[A-Za-z][A-Za-z0-9_]*\b", goal_source):
            if name.lower() in (
                set(FUNCTIONS)
                | {"and", "or", "not", "implies", "iff", "true", "false"}
            ):
                continue
            if name in called_names:
                continue
            if declared_domain == "group_theory" and name == "e":
                continue
            if declared_domain == "peano_arithmetic":
                inferred_kind = "Int"
            elif declared_domain == "boolean_lattice" or boolean_prompt:
                inferred_kind = "Bool"
            else:
                inferred_kind = "Real"
            variables.setdefault(name, inferred_kind)

    odd_match = re.fullmatch(r"(.+?)\s+is\s+(?:always\s+)?odd", goal_source, flags=re.IGNORECASE)
    even_match = re.fullmatch(r"(.+?)\s+is\s+(?:always\s+)?even", goal_source, flags=re.IGNORECASE)
    if odd_match or even_match:
        match = odd_match or even_match
        expression = match.group(1).strip(" ()")
        for name in re.findall(r"[A-Za-z][A-Za-z0-9_]*", expression):
            variables[name] = "Int"
        parity = 1 if odd_match else 0
        goal_source = f"({expression}) % 2 == {parity}"

    if (
        re.search(r"\barithmetic mean\b", goal_source, re.IGNORECASE)
        and re.search(r"\bgeometric mean\b", goal_source, re.IGNORECASE)
    ):
        real_names = [
            name for name, kind in variables.items()
            if kind in {"Real", "PosReal"}
        ]
        if len(real_names) < 2:
            raise ValueError(
                "The natural-language AM-GM prompt needs two declared real variables."
            )
        left, right = real_names[:2]
        goal_source = f"({left} + {right}) / 2 >= sqrt({left} * {right})"

    if counterexample_request:
        comparison = re.fullmatch(r"\s*(.+?)\s*(>=|<=|>|<|==|=)\s*(.+?)\s*", goal_source)
        if comparison:
            left, operator, right = comparison.groups()
            negations = {
                ">": "<=",
                ">=": "<",
                "<": ">=",
                "<=": ">",
                "==": "!=",
                "=": "!=",
            }
            goal_source = f"{left} {negations[operator]} {right}"
        else:
            claim = _parse_expression(goal_source, variables)
            goal_source = _render(sp.Not(claim))

    if declared_domain:
        domain = declared_domain
    elif re.search(r"\bboolean\b|\bimplies\b|\biff\b|\band\b|\bor\b|\bnot\b|->|=>", goal_source, re.I):
        domain = "boolean"
    elif re.search(r"\b(induction|sum\s*\()", goal_source, re.I):
        domain = "induction"
    elif re.search(r">=|<=|(?<![<>=])>(?!=)|(?<![<>=])<(?!=)", goal_source):
        domain = "inequality"
    elif any(kind in {"Int", "PosInt"} for kind in variables.values()) or "%" in goal_source or "gcd" in goal_source:
        domain = "number_theory"
    else:
        domain = "algebra"

    # Infer undeclared names only after declarations and simple language patterns.
    try:
        goal = _parse_expression(goal_source, variables)
        normalized_goal = (
            goal_source.strip()
            if domain in {
                "group_theory",
                "peano_arithmetic",
                "boolean_lattice",
                "twisted_magma",
            }
            else _render(goal)
        )
        normalized_assumptions = [
            _render(_parse_expression(assumption, variables))
            for assumption in assumptions
        ]
    except ValueError:
        raise
    except (TypeError, sp.SympifyError) as error:
        raise ValueError(f"Could not normalize prompt: {raw_prompt!r}") from error

    return ProofSpec(
        domain=domain,
        variables=variables,
        assumptions=normalized_assumptions,
        goal=normalized_goal,
        mode=mode,
    )


__all__ = ["ProofSpec", "parse_to_spec"]
