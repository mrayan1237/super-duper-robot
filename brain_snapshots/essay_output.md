# A Verified Neuro-Symbolic Study of Twisted Magma

**Generated:** Offline local synthesis  
**Domain:** twisted_magma  
**Verification status:** Evidence synthesis; no new proof supplied

## Abstract

This paper presents an offline, evidence-traceable analysis of Local theorem cluster for twisted_magma. The result is handled as a formal object rather than as a prose-only claim: its domain is twisted_magma, and the available proof trace records 0 rewrite or tactic steps, 0 explored planner states, and 0 pruned candidates. The associated SpatialBrain currently contains 332 nodes, of which 204 are semantic knowledge neurons and 152 are theorem nodes. We describe the local axiomatic basis, intermediate concepts, proof dependencies, and finite-model perturbation checks. When a solver result is unavailable or a mathematical independence claim is not established, that limitation is stated explicitly. The study is generated entirely from local proof traces, snapshots, and deterministic symbolic routines; it does not make network or external model calls.

**Keywords:** formal verification; symbolic rewriting; offline reasoning; neuro-symbolic systems; finite models; proof provenance

## 1. Historical and Axiomatic Foundations

The twisted-magma universe has an arbitrary carrier and a single binary operation, written *. Its only foundational postulate is (x * (y * z)) * x = (y * x) * (z * y), universally quantified over the carrier. No associativity, commutativity, identity, inverse, cancellation, or idempotence axiom is included. The exploration is therefore a search for consequences of one non-associative identity, not an application of group theory.

A formal postulate is used here as an explicit inference license. It is not a historical assertion about who first discovered a law, nor does the report infer facts that are absent from the source pack. The raw statement is preserved next to its interpretation so a reader can compare the mathematical scope of the prose with the exact rewrite schema used by the local prover.

**twisted_medial.** In symbols, `(x*(y*z))*x = (y*x)*(z*y)`. This postulate is a named premise in the twisted_magma rewrite system. Its exact scope is the equality shown; the proof engine applies it only after matching the displayed sub-expression and recording the resulting substitution. Every application is universally instantiated over the terms visible in its substitution record; it is not applied merely because the goal resembles the law.

No domain-tagged theorem was found in the local lemma bank at generation time. The paper therefore reports the raw postulates and the supplied proof trace without implying that an absent theorem has already been discovered.

## 2. Conceptual Architecture and Invented Abstractions

The spatial representation contains 332 total neural nodes and 204 semantic nodes in this snapshot. Of these, 152 carry the Theorem kind. These counts describe the serialized local graph; they are not a claim about a learned statistical model's parameter count or computational capacity. A theorem neuron is an indexed symbolic record attached to coordinates and synaptic relations, while proof validity still comes from explicit rewrite validators or solver checks.

The concept vocabulary associated with this domain includes `TwistedMedialTerm(x,y,z)`, `TwistedMedialImage(x,y,z)`. A named abstraction can compress presentation by giving a recurring sub-expression a stable label, but the proof trace must still expand or validate its definition. This separation prevents a convenient name from being mistaken for a new theorem.

No unique theorem neuron matched this topic. The analysis uses domain concepts and the wider theorem cluster instead of fabricating a coordinate for a nonexistent target node.

## 3. Proof Strategy and Hierarchical Subgoal Decomposition

The proof planner is configured with beam width 12 and depth limit 30. For the available run it reports 0 expanded planner states and 0 pruned candidates. The heuristic combines structural subterm overlap, token overlap, expression-size difference, and available spatial labels. It ranks candidate states; it never certifies their truth.

Bidirectional search begins at the source expression and the target, alternating bounded expansions and looking for a common structural state. A candidate is favored when it shares subterms and symbols with the opposite frontier while avoiding uncontrolled expression growth. Beam truncation makes resource use predictable, with the trade-off that a valid path can be missed; a failed bounded search must therefore be read as 'not found under these limits,' not as a proof of non-derivability.

Hierarchical decomposition supplies a second control on complexity. Top-level conjunctions and equality chains are broken into smaller goals, solved independently, and composed only when every required subgoal succeeds. The parent certificate stores this dependency tree. For induction-shaped problems, the engine distinguishes a base-case obligation from a successor-step obligation when the domain and proof method support that schema; it does not infer a valid induction principle solely from the appearance of S or Sum.

## 4. Complete Formal Derivation with Pedagogical Commentary

The following sequence is transcribed from the proof result rather than reconstructed from a desired textbook argument. A recorded rewrite step includes the before-term, after-term, rule identifier, substitution, and direction. In particular, reverse use of a law means the equality was applied from right to left; it does not mean that the mathematical implication was reversed.

No step-by-step proof result was supplied. The paper can describe the selected theorem cluster, but it does not invent a derivation.

The dependency diagram below deliberately separates goal structure from the spatial OBJ visualization. Each edge means that the child obligation contributes to the parent proof certificate; it does not assert that the child is a stronger theorem.

```mermaid
graph TD
  Goal[Theorem goal]
  Goal --> Search[Verified proof trace]
  Search --> QED[Final Q.E.D.]
```

The mechanical verifier checks each rewrite using structural matching and substitution, or checks a solver result using the configured symbolic backend. SymPy normalization is an exact transformation for the supported expression fragment. Z3 is consulted for supported typed arithmetic or Boolean formulas. Neither the essay generator nor the diagram adds inference rules to the underlying proof.

## 5. Countermodel and Boundary Analysis

Countermodel analysis is carried out as a finite-model stress test. For each domain postulate in turn, the local checker attempts to satisfy all remaining postulates while falsifying at least one instance of the omitted law over a finite carrier of size two or three. A satisfying operation table is an exact countermodel to the implication from the remaining listed laws to the omitted law. It is not automatically a proof that the postulate is necessary in every alternative axiom system or every infinite model.

Omitting `twisted_medial` while retaining the other listed laws has a size-2 model. The violating assignment is `{'x': 'Essay_twisted_magma_2_0_v0', 'y': 'Essay_twisted_magma_2_0_v1', 'z': 'Essay_twisted_magma_2_0_v0'}`, and the two sides of the omitted equation evaluate to `['Essay_twisted_magma_2_0_v0', 'Essay_twisted_magma_2_0_v1']`. Distinguished constants are `{}`; its exact finite operation tables are mul: Essay_twisted_magma_2_0_v0, Essay_twisted_magma_2_0_v0 -> Essay_twisted_magma_2_0_v0, Essay_twisted_magma_2_0_v0, Essay_twisted_magma_2_0_v1 -> Essay_twisted_magma_2_0_v1, Essay_twisted_magma_2_0_v1, Essay_twisted_magma_2_0_v0 -> Essay_twisted_magma_2_0_v0, Essay_twisted_magma_2_0_v1, Essay_twisted_magma_2_0_v1 -> Essay_twisted_magma_2_0_v0. Z3 returned SAT for the conjunction of every retained law instance and the negation of at least one omitted-law instance. This demonstrates independence from this finite fragment, not a claim about a stronger textbook axiomatisation.

**Finite conjecture test:** `x * y = y * x` is not a consequence in all checked finite models. Z3 found the smallest countermodel at order 3; the violating assignment is `{'x': 0, 'y': 2}`, under which the left and right sides evaluate to `{'lhs': 1, 'rhs': 0}`. The exact multiplication table, with row index first and elements 0 through 2, is `0: [1, 1, 1]; 1: [1, 1, 1]; 2: [0, 0, 1]`. Every one of the 27 instances of the sole twisted-medial postulate was asserted in the SAT query.

**Finite conjecture test:** `x * x = x` is not a consequence in all checked finite models. Z3 found the smallest countermodel at order 2; the violating assignment is `{'x': 0}`, under which the left and right sides evaluate to `{'lhs': 1, 'rhs': 0}`. The exact multiplication table, with row index first and elements 0 through 1, is `0: [1, 1]; 1: [1, 1]`. Every one of the 8 instances of the sole twisted-medial postulate was asserted in the SAT query.

## 6. Spatial Brain Topology and Open Conjectures

The graph has 332 vertices and 14489 directed synapses. The theorem neuron coordinate is `not resolved`. Nearby semantic records are given above; their coordinates support interactive inspection and heuristic retrieval, while edge confidence and weight report stored evidence strength rather than logical necessity.

Open questions are taken from the brain's own curiosity ranking. They identify isolated or low-confidence concepts and nearby missing links; they are prompts for additional local sources, not claims that the underlying mathematics is unresolved.

**Open question.** Can you provide a trusted definition, source, or proof connecting DoubleNegation(a) to the related STEM ideas? The graph identifies this gap because isolated from other ingested concepts; may be missing a link to nearby Theorem: op3 has identity zero.

**Open question.** Can you provide a trusted definition, source, or proof connecting DoubleSuccessor(a) to the related STEM ideas? The graph identifies this gap because isolated from other ingested concepts; may be missing a link to nearby Theorem: op14 identity for n + 0 = n.

**Open question.** Can you provide a trusted definition, source, or proof connecting Lemma: x = e*inv(inv(x)) to the related STEM ideas? The graph identifies this gap because isolated from other ingested concepts; may be missing a link to nearby Theorem: peano_arithmetic: (a+S(0)) = S(a).

**Open question.** Can you provide a trusted definition, source, or proof connecting NestedProduct(a,b,c) to the related STEM ideas? The graph identifies this gap because isolated from other ingested concepts; may be missing a link to nearby Theorem: op13 is commutative.

**Open question.** Can you provide a trusted definition, source, or proof connecting SuccessorSum(a) to the related STEM ideas? The graph identifies this gap because isolated from other ingested concepts; may be missing a link to nearby Theorem: peano_arithmetic: (a+S(S(0))) = S(S(a)).

**Candidate conjecture (unverified).** Does the current theorem remain derivable if one premise is replaced by a strictly weaker condition? This is a conjecture-design prompt, not a result; the omission models above are useful starting points. It should be added to the lemma bank only after the formal prover returns and stores a complete verified derivation.

**Candidate conjecture (unverified).** Can the abstraction `TwistedMedialTerm(x,y,z)` be characterized by a shorter set of domain equations, and can that characterization be proved equivalent to its stored definition? It should be added to the lemma bank only after the formal prover returns and stores a complete verified derivation.

**Candidate conjecture (unverified).** Can a second proof path reach the same target with fewer rewrite steps while preserving the same postulate provenance? The current beam search optimizes a bounded structural heuristic, so this question can be tested locally by recording a shorter certificate. It should be added to the lemma bank only after the formal prover returns and stores a complete verified derivation.

## 7. Reproducibility and Limitations

The contribution of this synthesis is an auditable bridge between symbolic proof objects and a spatially indexed knowledge graph. The formal trace carries the mathematical burden; the graph supplies context and navigation; and the narrative explains how the recorded evidence fits together. These roles remain intentionally distinct.

All computations described here are reproducible offline from the repository's Python code, the selected proof specification, and local JSON snapshots. The finite-model omission checks are bounded to small carriers and disclose their solver status. A future study could extend the model bound, add domain-specific induction certificates, and compare alternative proof paths without introducing external APIs or treating generated prose as proof.
