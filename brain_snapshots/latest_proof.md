# Formal Proof: a + S(S(S(S(S(0))))) = S(S(S(S(S(a)))))

## Theorem Statement & Domain Postulates

- **Domain:** `peano_arithmetic`
- **Status:** PROVEN
- **Goal:** `a + S(S(S(S(S(0))))) = S(S(S(S(S(a)))))`

- `add_zero`: `a+0 = a`
- `add_successor`: `a+S(b) = S(a+b)`

## Proof Strategy & Subgoal Tree

- **theorem:** `a + S(S(S(S(S(0))))) = S(S(S(S(S(a)))))`
  - **verified_lemma:** `(a+S(S(0))) = S(S(a))`
  - **verified_rewrite:** `(a+S(S(S(S(S(0)))))) = S((a+S(S(S(S(0))))))`
  - **verified_rewrite:** `S((a+S(S(S(S(0)))))) = S(S((a+S(S(S(0))))))`
  - **verified_rewrite:** `S(S((a+S(S(S(0)))))) = S(S(S((a+S(S(0))))))`
  - **verified_rewrite:** `S(S(S((a+S(S(0)))))) = S(S(S(S(S(a)))))`

The planner uses bounded bidirectional best-first rewrite search (beam width 12, depth limit 30) and verifies each accepted transition against its postulate, lemma, or symbolic checker.

## Detailed Step-by-Step Derivation

1. Apply **`add_successor`** from `postulate` with substitution `{"a": "a", "b": "S(S(S(S(0))))"}`.
   - Before: `(a+S(S(S(S(S(0))))))`
   - After: `S((a+S(S(S(S(0))))))`
   - Why valid: the matched term and replacement were checked against the recorded rewrite rule.
2. Apply **`add_successor`** from `postulate` with substitution `{"a": "a", "b": "S(S(S(0)))"}`.
   - Before: `S((a+S(S(S(S(0))))))`
   - After: `S(S((a+S(S(S(0))))))`
   - Why valid: the matched term and replacement were checked against the recorded rewrite rule.
3. Apply **`add_successor`** from `postulate` with substitution `{"a": "a", "b": "S(S(0))"}`.
   - Before: `S(S((a+S(S(S(0))))))`
   - After: `S(S(S((a+S(S(0))))))`
   - Why valid: the matched term and replacement were checked against the recorded rewrite rule.
4. Apply **`lemma:(a+S(S(0))) = S(S(a))`** from `lemma` with substitution `{"a": "a"}`.
   - Before: `S(S(S((a+S(S(0))))))`
   - After: `S(S(S(S(S(a)))))`
   - Why valid: the matched term and replacement were checked against the recorded rewrite rule.

**Outcome detail:** Verified 4 equational rewrite steps from peano_arithmetic premises.

## Verification Summary

- **Planner nodes explored:** 514
- **Planner nodes pruned:** 399
- **Proof depth:** 4
- **Proof-tree nodes:** 6
- **Tactics:** postulate_rewrite_search, lemma_substitution
- **Z3 result:** not used
- **Transition checks:** 4 rewrite steps individually verified.
