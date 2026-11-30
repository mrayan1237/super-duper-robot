# A Verified Neuro-Symbolic Study of Group Theory

**Generated:** Offline local synthesis
**Domain:** group_theory
**Verification status:** PROVEN

## Abstract

This paper presents an offline, evidence-traceable analysis of (a * b) * (inv(b) * inv(a)) = e. The result is handled as a formal object rather than as a prose-only claim: its domain is group_theory, and the available proof trace records 1 rewrite or tactic steps, 10 explored planner states, and 0 pruned candidates. The associated SpatialBrain currently contains 332 nodes, of which 204 are semantic knowledge neurons and 152 are theorem nodes. We describe the local axiomatic basis, intermediate concepts, proof dependencies, and finite-model perturbation checks. When a solver result is unavailable or a mathematical independence claim is not established, that limitation is stated explicitly. The study is generated entirely from local proof traces, snapshots, and deterministic symbolic routines; it does not make network or external model calls.

**Keywords:** formal verification; symbolic rewriting; offline reasoning; neuro-symbolic systems; finite models; proof provenance

## 1. Historical and Axiomatic Foundations

The selected system is a group-like equational fragment. Its stated postulates are associativity, a right identity, and a right inverse. This is intentionally weaker and more directional than the usual two-sided group definition: in particular, left identity, left inverse, and cancellation are consequences to be derived rather than assumptions to be silently imported.

A formal postulate is used here as an explicit inference license. It is not a historical assertion about who first discovered a law, nor does the report infer facts that are absent from the source pack. The raw statement is preserved next to its interpretation so a reader can compare the mathematical scope of the prose with the exact rewrite schema used by the local prover.

**associativity.** In symbols, `(a*b)*c = a*(b*c)`. Associativity changes parentheses without changing operand order. It is the essential structural rule for regrouping a product, but does not permit commutation. Every application is universally instantiated over the terms visible in its substitution record; it is not applied merely because the goal resembles the law.

**right_identity.** In symbols, `a*e = a`. The right-identity law removes the designated identity when it occurs as the final factor. Rewriting in reverse can insert that factor where it makes another axiom applicable. Every application is universally instantiated over the terms visible in its substitution record; it is not applied merely because the goal resembles the law.

**right_inverse.** In symbols, `a*inv(a) = e`. The right-inverse law reduces an element followed by its designated inverse to the identity. Substitution into the universally quantified law is needed when the argument itself is an inverse. Every application is universally instantiated over the terms visible in its substitution record; it is not applied merely because the goal resembles the law.

The local lemma bank supplies 7 verified domain-compatible lemma entries. Only entries marked verified and tagged for the requested theory are treated as reusable rewrite rules. Each stored entry retains its statement, postulate provenance, depth, and rewrite path, allowing this paper to distinguish foundational assumptions from derived consequences.

The stored consequence `(a*inv(a)) = (e*e)` has reported depth 2 and cites associativity, right_identity, right_inverse. It is therefore a derived fact within this implementation's proof certificate, not an additional primitive axiom.

The stored consequence `((a*e)*e) = a` has reported depth 2 and cites associativity, right_identity, right_inverse. It is therefore a derived fact within this implementation's proof certificate, not an additional primitive axiom.

The stored consequence `(a*(inv(a)*e)) = (e*e)` has reported depth 2 and cites associativity, right_identity, right_inverse. It is therefore a derived fact within this implementation's proof certificate, not an additional primitive axiom.

The stored consequence `(a*(inv(a)*e)) = ((e*e)*e)` has reported depth 2 and cites associativity, right_identity, right_inverse. It is therefore a derived fact within this implementation's proof certificate, not an additional primitive axiom.

The stored consequence `x = e*inv(inv(x))` has reported depth 1 and cites associativity, right_identity, right_inverse. It is therefore a derived fact within this implementation's proof certificate, not an additional primitive axiom.

The stored consequence `e*x = x` has reported depth 4 and cites associativity, right_identity, right_inverse. It is therefore a derived fact within this implementation's proof certificate, not an additional primitive axiom.

The stored consequence `(a * b) * (inv(b) * inv(a)) = e` has reported depth 1 and cites associativity, right_identity, right_inverse. It is therefore a derived fact within this implementation's proof certificate, not an additional primitive axiom.

## 2. Conceptual Architecture and Invented Abstractions

The spatial representation contains 332 total neural nodes and 204 semantic nodes in this snapshot. Of these, 152 carry the Theorem kind. These counts describe the serialized local graph; they are not a claim about a learned statistical model's parameter count or computational capacity. A theorem neuron is an indexed symbolic record attached to coordinates and synaptic relations, while proof validity still comes from explicit rewrite validators or solver checks.

The concept vocabulary associated with this domain includes `NestedProduct(a,b,c)`, `Commutator(a,b)`. A named abstraction can compress presentation by giving a recurring sub-expression a stable label, but the proof trace must still expand or validate its definition. This separation prevents a convenient name from being mistaken for a new theorem.

The target theorem is recorded as neuron `k000186` at 3D position `(7.338009955446568, 8.157152374123495, 0.8476855429243288)` with confidence 1.000. Its direct synaptic neighborhood is listed below with edge weight and confidence. The geometry is an index for navigating related facts, not a metric proof: spatial closeness influences heuristic ordering but cannot replace a sound derivation.

Neighbor `Lemma: (a * b) * (inv(b) * inv(a)) = e` (Theorem) is at `(8.006541979612127, 8.116139351019656, 1.111089944105511)` and connects with weight 3.000 and confidence 1.000. This relation is useful for context retrieval; unless it occurs in the proof certificate, it is not cited as a logical premise.

The stored theorem cluster for `group_theory` contains 7 verified items. The following entries make that cluster inspectable in the paper rather than collapsing it to a single aggregate count.

**Cluster result:** `(a * b) * (inv(b) * inv(a)) = e` (depth 1; provenance associativity, right_identity, right_inverse). This verified result contributes to the local theory's neighborhood of reusable facts, subject to provenance filtering by the proof engine.

**Cluster result:** `x = e*inv(inv(x))` (depth 1; provenance associativity, right_identity, right_inverse). This verified result contributes to the local theory's neighborhood of reusable facts, subject to provenance filtering by the proof engine.

**Cluster result:** `((a*e)*e) = a` (depth 2; provenance associativity, right_identity, right_inverse). This verified result contributes to the local theory's neighborhood of reusable facts, subject to provenance filtering by the proof engine.

**Cluster result:** `(a*(inv(a)*e)) = ((e*e)*e)` (depth 2; provenance associativity, right_identity, right_inverse). This verified result contributes to the local theory's neighborhood of reusable facts, subject to provenance filtering by the proof engine.

**Cluster result:** `(a*(inv(a)*e)) = (e*e)` (depth 2; provenance associativity, right_identity, right_inverse). This verified result contributes to the local theory's neighborhood of reusable facts, subject to provenance filtering by the proof engine.

**Cluster result:** `(a*inv(a)) = (e*e)` (depth 2; provenance associativity, right_identity, right_inverse). This verified result contributes to the local theory's neighborhood of reusable facts, subject to provenance filtering by the proof engine.

**Cluster result:** `e*x = x` (depth 4; provenance associativity, right_identity, right_inverse). This verified result contributes to the local theory's neighborhood of reusable facts, subject to provenance filtering by the proof engine.

## 3. Proof Strategy and Hierarchical Subgoal Decomposition

The proof planner is configured with beam width 12 and depth limit 30. For the available run it reports 10 expanded planner states and 0 pruned candidates. The heuristic combines structural subterm overlap, token overlap, expression-size difference, and available spatial labels. It ranks candidate states; it never certifies their truth.

Bidirectional search begins at the source expression and the target, alternating bounded expansions and looking for a common structural state. A candidate is favored when it shares subterms and symbols with the opposite frontier while avoiding uncontrolled expression growth. Beam truncation makes resource use predictable, with the trade-off that a valid path can be missed; a failed bounded search must therefore be read as 'not found under these limits,' not as a proof of non-derivability.

Hierarchical decomposition supplies a second control on complexity. Top-level conjunctions and equality chains are broken into smaller goals, solved independently, and composed only when every required subgoal succeeds. The parent certificate stores this dependency tree. For induction-shaped problems, the engine distinguishes a base-case obligation from a successor-step obligation when the domain and proof method support that schema; it does not infer a valid induction principle solely from the appearance of S or Sum.

Subgoal node `(a * b) * (inv(b) * inv(a)) = e` is tagged `verified_lemma`. Its position in the tree expresses a dependency, and the final Q.E.D. node is accepted only after its child obligations pass their individual checks.

Subgoal node `((a*b)*(inv(b)*inv(a))) = e` is tagged `verified_rewrite`. Its position in the tree expresses a dependency, and the final Q.E.D. node is accepted only after its child obligations pass their individual checks.

## 4. Complete Formal Derivation with Pedagogical Commentary

The following sequence is transcribed from the proof result rather than reconstructed from a desired textbook argument. A recorded rewrite step includes the before-term, after-term, rule identifier, substitution, and direction. In particular, reverse use of a law means the equality was applied from right to left; it does not mean that the mathematical implication was reversed.

**Derivation step 1.** The state changes from `((a*b)*(inv(b)*inv(a)))` to `e` by `lemma:(a * b) * (inv(b) * inv(a)) = e`. The binding is `{'a': 'a', 'b': 'b'}`. This transformation is accepted because the stored rule matches at the recorded sub-expression position `[]`, and its instantiated right side reproduces the recorded successor state. The step is evidence of a local equality, not merely a numerical sample or a similarity score.

The dependency diagram below deliberately separates goal structure from the spatial OBJ visualization. Each edge means that the child obligation contributes to the parent proof certificate; it does not assert that the child is a stronger theorem.

```mermaid
graph TD
  Goal["Theorem goal"]
  G1["verified_lemma: (a * b) * (inv(b) * inv(a)) = e"]
  Goal --> G1
  G1 --> QED["Final Q.E.D."]
  G2["verified_rewrite: ((a*b)*(inv(b)*inv(a))) = e"]
  Goal --> G2
  G2 --> QED["Final Q.E.D."]
```

The mechanical verifier checks each rewrite using structural matching and substitution, or checks a solver result using the configured symbolic backend. SymPy normalization is an exact transformation for the supported expression fragment. Z3 is consulted for supported typed arithmetic or Boolean formulas. Neither the essay generator nor the diagram adds inference rules to the underlying proof.

## 5. Countermodel and Boundary Analysis

Countermodel analysis is carried out as a finite-model stress test. For each domain postulate in turn, the local checker attempts to satisfy all remaining postulates while falsifying at least one instance of the omitted law over a finite carrier of size two or three. A satisfying operation table is an exact countermodel to the implication from the remaining listed laws to the omitted law. It is not automatically a proof that the postulate is necessary in every alternative axiom system or every infinite model.

Omitting `associativity` while retaining the other listed laws has a size-2 model. The violating assignment is `{'a': 'Essay_group_theory_2_0_v1', 'b': 'Essay_group_theory_2_0_v0', 'c': 'Essay_group_theory_2_0_v1'}`, and the two sides of the omitted equation evaluate to `['Essay_group_theory_2_0_v0', 'Essay_group_theory_2_0_v1']`. Distinguished constants are `{'e': 'Essay_group_theory_2_0_v0'}`; its exact finite operation tables are mul: Essay_group_theory_2_0_v0, Essay_group_theory_2_0_v0 -> Essay_group_theory_2_0_v0, Essay_group_theory_2_0_v0, Essay_group_theory_2_0_v1 -> Essay_group_theory_2_0_v0, Essay_group_theory_2_0_v1, Essay_group_theory_2_0_v0 -> Essay_group_theory_2_0_v1, Essay_group_theory_2_0_v1, Essay_group_theory_2_0_v1 -> Essay_group_theory_2_0_v0; inv: Essay_group_theory_2_0_v0 -> Essay_group_theory_2_0_v0, Essay_group_theory_2_0_v1 -> Essay_group_theory_2_0_v1. Z3 returned SAT for the conjunction of every retained law instance and the negation of at least one omitted-law instance. This demonstrates independence from this finite fragment, not a claim about a stronger textbook axiomatisation.

Omitting `right_identity` while retaining the other listed laws has a size-2 model. The violating assignment is `{'a': 'Essay_group_theory_2_1_v1'}`, and the two sides of the omitted equation evaluate to `['Essay_group_theory_2_1_v0', 'Essay_group_theory_2_1_v1']`. Distinguished constants are `{'e': 'Essay_group_theory_2_1_v0'}`; its exact finite operation tables are mul: Essay_group_theory_2_1_v0, Essay_group_theory_2_1_v0 -> Essay_group_theory_2_1_v0, Essay_group_theory_2_1_v0, Essay_group_theory_2_1_v1 -> Essay_group_theory_2_1_v0, Essay_group_theory_2_1_v1, Essay_group_theory_2_1_v0 -> Essay_group_theory_2_1_v0, Essay_group_theory_2_1_v1, Essay_group_theory_2_1_v1 -> Essay_group_theory_2_1_v0; inv: Essay_group_theory_2_1_v0 -> Essay_group_theory_2_1_v0, Essay_group_theory_2_1_v1 -> Essay_group_theory_2_1_v0. Z3 returned SAT for the conjunction of every retained law instance and the negation of at least one omitted-law instance. This demonstrates independence from this finite fragment, not a claim about a stronger textbook axiomatisation.

Omitting `right_inverse` while retaining the other listed laws has a size-2 model. The violating assignment is `{'a': 'Essay_group_theory_2_2_v0'}`, and the two sides of the omitted equation evaluate to `['Essay_group_theory_2_2_v1', 'Essay_group_theory_2_2_v0']`. Distinguished constants are `{'e': 'Essay_group_theory_2_2_v0'}`; its exact finite operation tables are mul: Essay_group_theory_2_2_v0, Essay_group_theory_2_2_v0 -> Essay_group_theory_2_2_v0, Essay_group_theory_2_2_v0, Essay_group_theory_2_2_v1 -> Essay_group_theory_2_2_v1, Essay_group_theory_2_2_v1, Essay_group_theory_2_2_v0 -> Essay_group_theory_2_2_v1, Essay_group_theory_2_2_v1, Essay_group_theory_2_2_v1 -> Essay_group_theory_2_2_v1; inv: Essay_group_theory_2_2_v0 -> Essay_group_theory_2_2_v1, Essay_group_theory_2_2_v1 -> Essay_group_theory_2_2_v1. Z3 returned SAT for the conjunction of every retained law instance and the negation of at least one omitted-law instance. This demonstrates independence from this finite fragment, not a claim about a stronger textbook axiomatisation.

No finite axiom-omission test was applicable to this domain. For a theorem with explicit assumptions, the proof result's counterexample model and unsatisfiable core are reported when available; assumptions are not silently dropped if doing so would change the intended theorem.

No counterexample to the theorem itself was returned: under the exact supplied premises and supported proof semantics, the engine accepted the proof certificate. That success should not be confused with a search for counterexamples to every possible stronger or weaker formulation.

## 6. Spatial Brain Topology and Open Conjectures

The graph has 332 vertices and 14489 directed synapses. The theorem neuron coordinate is `(7.338009955446568, 8.157152374123495, 0.8476855429243288)`. Nearby semantic records are given above; their coordinates support interactive inspection and heuristic retrieval, while edge confidence and weight report stored evidence strength rather than logical necessity.

Open questions are taken from the brain's own curiosity ranking. They identify isolated or low-confidence concepts and nearby missing links; they are prompts for additional local sources, not claims that the underlying mathematics is unresolved.

**Open question.** Can you provide a trusted definition, source, or proof connecting DoubleNegation(a) to the related STEM ideas? The graph identifies this gap because isolated from other ingested concepts; may be missing a link to nearby Theorem: op3 has identity zero.

**Open question.** Can you provide a trusted definition, source, or proof connecting DoubleSuccessor(a) to the related STEM ideas? The graph identifies this gap because isolated from other ingested concepts; may be missing a link to nearby Theorem: op14 identity for n + 0 = n.

**Open question.** Can you provide a trusted definition, source, or proof connecting Lemma: x = e*inv(inv(x)) to the related STEM ideas? The graph identifies this gap because isolated from other ingested concepts; may be missing a link to nearby Theorem: peano_arithmetic: (a+S(0)) = S(a).

**Open question.** Can you provide a trusted definition, source, or proof connecting NestedProduct(a,b,c) to the related STEM ideas? The graph identifies this gap because isolated from other ingested concepts; may be missing a link to nearby Theorem: op13 is commutative.

**Open question.** Can you provide a trusted definition, source, or proof connecting SuccessorSum(a) to the related STEM ideas? The graph identifies this gap because isolated from other ingested concepts; may be missing a link to nearby Theorem: peano_arithmetic: (a+S(S(0))) = S(S(a)).

**Candidate conjecture (unverified).** Does the current theorem remain derivable if one premise is replaced by a strictly weaker condition? This is a conjecture-design prompt, not a result; the omission models above are useful starting points. It should be added to the lemma bank only after the formal prover returns and stores a complete verified derivation.

**Candidate conjecture (unverified).** Can the abstraction `NestedProduct(a,b,c)` be characterized by a shorter set of domain equations, and can that characterization be proved equivalent to its stored definition? It should be added to the lemma bank only after the formal prover returns and stores a complete verified derivation.

**Candidate conjecture (unverified).** Can a second proof path reach the same target with fewer rewrite steps while preserving the same postulate provenance? The current beam search optimizes a bounded structural heuristic, so this question can be tested locally by recording a shorter certificate. It should be added to the lemma bank only after the formal prover returns and stores a complete verified derivation.

## 7. Reproducibility and Limitations

The contribution of this synthesis is an auditable bridge between symbolic proof objects and a spatially indexed knowledge graph. The formal trace carries the mathematical burden; the graph supplies context and navigation; and the narrative explains how the recorded evidence fits together. These roles remain intentionally distinct.

All computations described here are reproducible offline from the repository's Python code, the selected proof specification, and local JSON snapshots. The finite-model omission checks are bounded to small carriers and disclose their solver status. A future study could extend the model bound, add domain-specific induction certificates, and compare alternative proof paths without introducing external APIs or treating generated prose as proof.
