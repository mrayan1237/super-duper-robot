"""A small spatial spiking-neural-network simulator with structural plasticity."""

from __future__ import annotations

import json

from pathlib import Path
from typing import Iterable

import networkx as nx
import numpy as np


class SpatialBrain:
    """Simulate spiking neurons and learn directed synapses in 3D space."""

    STATE_VERSION = 1

    def __init__(
        self,
        N: int = 128,
        bounds: tuple[float, float, float] = (10.0, 10.0, 10.0),
        seed: int | None = None,
        *,
        _initialize: bool = True,
    ) -> None:
        if N < 2:
            raise ValueError("N must be at least 2 to provide input and output neurons.")
        if len(bounds) != 3 or any(not np.isfinite(side) or side <= 0 for side in bounds):
            raise ValueError("bounds must contain three positive, finite dimensions.")

        self.N = int(N)
        self.bounds = tuple(float(side) for side in bounds)
        self.seed = seed
        self.rng = np.random.default_rng(seed)
        self.graph = nx.DiGraph()
        self.step_count = 0
        self.total_spikes = 0
        self.new_synapses_grown = 0
        self.synapses_pruned = 0
        self.previous_spikes: list[str] = []
        self.ingested_files: dict[str, str] = {}
        self._next_knowledge_id = 0
        self.input_neurons: list[str] = []
        self.output_neurons: list[str] = []
        self.learning_rate = 0.08
        self.synapse_decay = 0.002
        self.prune_threshold = 0.05
        self.plasticity_window = 2

        if _initialize:
            self._initialize_neurons()
            self._initialize_scaffold()

    def _initialize_neurons(self) -> None:
        sensory_count = max(1, self.N // 10)
        sensory_count = min(sensory_count, self.N // 2)
        self.input_neurons = [f"n{i:04d}" for i in range(sensory_count)]
        self.output_neurons = [
            f"n{i:04d}" for i in range(self.N - sensory_count, self.N)
        ]
        used_positions: set[tuple[float, float, float]] = set()

        for index in range(self.N):
            neuron_id = f"n{index:04d}"
            if neuron_id in self.input_neurons:
                fixed_axis = 0.0
            elif neuron_id in self.output_neurons:
                fixed_axis = self.bounds[0]
            else:
                fixed_axis = float(self.rng.uniform(0.0, self.bounds[0]))

            while True:
                position = (
                    fixed_axis,
                    float(self.rng.uniform(0.0, self.bounds[1])),
                    float(self.rng.uniform(0.0, self.bounds[2])),
                )
                if position not in used_positions:
                    used_positions.add(position)
                    break

            self.graph.add_node(
                neuron_id,
                label=f"Concept {neuron_id}",
                kind="Concept",
                confidence=0.5,
                source_count=0,
                sources=[],
                spiking=False,
                semantic=False,
                position=position,
                voltage=0.0,
                threshold=float(self.rng.uniform(0.65, 0.8)),
                leak_rate=float(self.rng.uniform(0.1, 0.25)),
                last_spike_step=-self.plasticity_window - 1,
            )

    def _initialize_scaffold(self) -> None:
        """Connect neurons in a bidirectional chain so input can reach output."""
        ordered = sorted(
            self.graph.nodes,
            key=lambda neuron_id: (
                self.graph.nodes[neuron_id]["position"][0],
                neuron_id,
            ),
        )
        for source, target in zip(ordered, ordered[1:]):
            self.graph.add_edge(source, target, weight=0.7, last_used_step=-1)
            self.graph.add_edge(target, source, weight=0.7, last_used_step=-1)

    def _normalize_input(self, input_spikes: Iterable[str] | None) -> set[str]:
        if input_spikes is None:
            return set()
        spikes = set(input_spikes)
        invalid = spikes.difference(self.input_neurons)
        if invalid:
            raise ValueError(f"Input spikes must be sensory neuron IDs: {sorted(invalid)}")
        return spikes

    def step(self, input_spikes: Iterable[str] | None = None) -> list[str]:
        """Advance the network one time step and return the neurons that fired."""
        forced_spikes = self._normalize_input(input_spikes)
        incoming = {neuron_id: 0.0 for neuron_id in self.graph.nodes}

        for source in self.previous_spikes:
            for target, edge_data in self.graph[source].items():
                incoming[target] += edge_data["weight"]
                edge_data["last_used_step"] = self.step_count

        fired: list[str] = []
        for neuron_id, neuron_data in self.graph.nodes(data=True):
            neuron_data["voltage"] = (
                neuron_data["voltage"] * (1.0 - neuron_data["leak_rate"])
                + incoming[neuron_id]
            )
            if neuron_id in forced_spikes or neuron_data["voltage"] >= neuron_data["threshold"]:
                neuron_data["voltage"] = 0.0
                fired.append(neuron_id)

        fired_set = set(fired)
        for source, target, edge_data in list(self.graph.edges(data=True)):
            if edge_data["last_used_step"] != self.step_count:
                edge_data["weight"] -= self.synapse_decay
            if edge_data["weight"] < self.prune_threshold:
                self.graph.remove_edge(source, target)
                self.synapses_pruned += 1

        recent_sources = {
            neuron_id
            for neuron_id, neuron_data in self.graph.nodes(data=True)
            if self.step_count - neuron_data["last_spike_step"] <= self.plasticity_window
        }
        recent_sources.update(fired_set)
        for target in fired:
            for source in recent_sources:
                if source == target:
                    continue
                if self.graph.has_edge(source, target):
                    self.graph[source][target]["weight"] = min(
                        3.0, self.graph[source][target]["weight"] + self.learning_rate
                    )
                else:
                    self.graph.add_edge(
                        source,
                        target,
                        weight=self.learning_rate + 0.1,
                        last_used_step=-1,
                    )
                    self.new_synapses_grown += 1

        for neuron_id in fired:
            self.graph.nodes[neuron_id]["last_spike_step"] = self.step_count
        for neuron_id, neuron_data in self.graph.nodes(data=True):
            neuron_data["spiking"] = neuron_id in fired_set

        self.previous_spikes = fired
        self.total_spikes += len(fired)
        self.step_count += 1
        return fired

    def add_knowledge_node(
        self,
        label: str,
        kind: str = "Concept",
        *,
        confidence: float = 0.5,
        source: str | None = None,
        related_to: Iterable[str] = (),
        definition: str | None = None,
    ) -> str:
        """Create or reinforce a labeled semantic node and attach it to the graph."""
        if kind not in {"Concept", "Axiom", "Theorem"}:
            raise ValueError("kind must be Concept, Axiom, or Theorem.")
        if not label.strip():
            raise ValueError("A knowledge node must have a non-empty label.")
        if not 0.0 <= confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1.")

        existing = next(
            (
                node_id
                for node_id, data in self.graph.nodes(data=True)
                if data.get("semantic", False)
                and data.get("kind") == kind
                and data.get("label", "").casefold() == label.casefold()
            ),
            None,
        )
        if existing is not None:
            data = self.graph.nodes[existing]
            old_sources = set(data.get("sources", []))
            if source and source not in old_sources:
                data["sources"] = sorted(old_sources | {source})
                data["source_count"] = len(data["sources"])
                data["confidence"] = 1.0 - (
                    (1.0 - float(data.get("confidence", 0.5))) * (1.0 - confidence)
                )
            elif not source:
                data["confidence"] = max(float(data.get("confidence", 0.5)), confidence)
            node_id = existing
        else:
            node_id = f"k{self._next_knowledge_id:06d}"
            while node_id in self.graph:
                self._next_knowledge_id += 1
                node_id = f"k{self._next_knowledge_id:06d}"
            self._next_knowledge_id += 1
            related = [node for node in related_to if node in self.graph]
            position = self._unique_position(related[0] if related else None)
            node_data = {
                "label": label,
                "kind": kind,
                "confidence": confidence,
                "source_count": int(bool(source)),
                "sources": [source] if source else [],
                "spiking": False,
                "semantic": True,
                "position": position,
                "voltage": 0.0,
                "threshold": 0.7,
                "leak_rate": 0.15,
                "last_spike_step": -self.plasticity_window - 1,
            }
            if definition is not None:
                node_data["definition"] = definition
            self.graph.add_node(node_id, **node_data)
            if not related:
                related = [
                    min(
                        self.graph.nodes,
                        key=lambda candidate: self._distance(
                            position, self.graph.nodes[candidate]["position"]
                        ),
                    )
                ]
            for other in related:
                if other != node_id:
                    self.reinforce_synapse(other, node_id, confidence=confidence)
                    self.reinforce_synapse(node_id, other, confidence=confidence)
            return node_id

        if definition is not None:
            self.graph.nodes[node_id]["definition"] = definition
        for other in related_to:
            if other in self.graph and other != node_id:
                self.reinforce_synapse(other, node_id, confidence=confidence)
                self.reinforce_synapse(node_id, other, confidence=confidence)
        return node_id

    @staticmethod
    def _distance(
        first: Iterable[float], second: Iterable[float]
    ) -> float:
        return float(np.linalg.norm(np.asarray(tuple(first)) - np.asarray(tuple(second))))

    def _unique_position(self, near: str | None = None) -> tuple[float, float, float]:
        occupied = {tuple(data["position"]) for _, data in self.graph.nodes(data=True)}
        for _ in range(1000):
            if near is None:
                point = self.rng.uniform((0.0, 0.0, 0.0), self.bounds)
            else:
                origin = np.asarray(self.graph.nodes[near]["position"], dtype=float)
                point = np.clip(
                    origin + self.rng.normal(0.0, 0.35, size=3),
                    (0.0, 0.0, 0.0),
                    self.bounds,
                )
            position = tuple(float(axis) for axis in point)
            if position not in occupied:
                return position
        raise RuntimeError("Unable to allocate a unique 3D neuron coordinate.")

    def reinforce_synapse(
        self,
        source: str,
        target: str,
        *,
        confidence: float = 0.5,
        weight: float = 0.2,
        verified: bool = False,
    ) -> None:
        """Strengthen a supported relation and retain its evidence metadata."""
        if source not in self.graph or target not in self.graph:
            raise KeyError("Both synapse endpoints must exist in the brain.")
        edge = self.graph.get_edge_data(source, target)
        if edge is None:
            self.graph.add_edge(
                source,
                target,
                weight=max(self.prune_threshold, weight),
                confidence=confidence,
                source_count=1,
                verified=verified,
                last_used_step=-1,
            )
            self.new_synapses_grown += 1
            return
        edge["weight"] = min(3.0, float(edge["weight"]) + weight)
        edge["confidence"] = 1.0 - (
            (1.0 - float(edge.get("confidence", 0.5))) * (1.0 - confidence)
        )
        edge["source_count"] = int(edge.get("source_count", 0)) + 1
        edge["verified"] = bool(edge.get("verified", False) or verified)

    def revise_belief(
        self,
        source: str,
        target: str,
        *,
        confidence: float,
        verified: bool = False,
        contradicts: bool = False,
    ) -> str:
        """Reinforce a fact or decay a contradicted lower-confidence synapse."""
        if not 0.0 <= confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1.")
        edge = self.graph.get_edge_data(source, target)
        if contradicts and edge is not None:
            old_confidence = float(edge.get("confidence", 0.5))
            if verified or confidence > old_confidence:
                edge["weight"] *= 0.01
                edge["confidence"] = min(old_confidence, 1.0 - confidence)
                edge["contradicted"] = True
                if edge["weight"] < self.prune_threshold:
                    self.graph.remove_edge(source, target)
                    self.synapses_pruned += 1
                    return "pruned"
                return "decayed"
            return "retained"
        self.reinforce_synapse(source, target, confidence=confidence, verified=verified)
        return "reinforced"

    def get_curiosity_targets(self, top_k: int = 3) -> list[dict[str, object]]:
        """Rank semantic nodes with sparse, uncertain, or spatially missing links."""
        if top_k < 1:
            return []
        semantic_nodes = [
            node
            for node, data in self.graph.nodes(data=True)
            if data.get("semantic", False)
        ]
        if not semantic_nodes:
            return [{
                "node_id": None,
                "label": "Local STEM knowledge",
                "reason": "No books or semantic concepts have been ingested yet.",
                "question": "Which local STEM book, definition, or proof should I read first?",
                "score": 1.0,
            }][:top_k]

        candidates: dict[str, dict[str, object]] = {}
        for node in semantic_nodes:
            data = self.graph.nodes[node]
            semantic_neighbors = sum(
                self.graph.nodes[neighbor].get("semantic", False)
                for neighbor in set(self.graph.predecessors(node)) | set(self.graph.successors(node))
            )
            confidence = float(data.get("confidence", 0.5))
            reasons = []
            score = 0.0
            if semantic_neighbors == 0:
                reasons.append("isolated from other ingested concepts")
                score += 1.0
            elif semantic_neighbors == 1:
                reasons.append("has very few semantic connections")
                score += 0.45
            if confidence < 0.65:
                reasons.append(f"low confidence ({confidence:.2f})")
                score += 0.65 - confidence
            nearest: tuple[str, float] | None = None
            for other in semantic_nodes:
                if other == node:
                    continue
                distance = self._distance(
                    data["position"], self.graph.nodes[other]["position"]
                )
                connected = self.graph.has_edge(node, other) or self.graph.has_edge(other, node)
                if not connected and distance < 2.0 and (
                    nearest is None or distance < nearest[1]
                ):
                    nearest = (other, distance)
            if nearest:
                reasons.append(
                    f"may be missing a link to nearby {self.graph.nodes[nearest[0]]['label']}"
                )
                score += 0.5
            if reasons:
                candidates[node] = {
                    "node_id": node,
                    "label": data.get("label", node),
                    "reason": "; ".join(reasons),
                    "question": (
                        f"Can you provide a trusted definition, source, or proof connecting "
                        f"{data.get('label', node)} to the related STEM ideas?"
                    ),
                    "score": score,
                }
        return sorted(
            candidates.values(),
            key=lambda item: (-float(item["score"]), str(item["label"])),
        )[:top_k]

    def generate_curiosity_prompt(self) -> str:
        """Render targeted, actionable questions about current knowledge gaps."""
        targets = self.get_curiosity_targets()
        return "\n".join(
            f"{index}. {target['question']} (gap: {target['reason']})"
            for index, target in enumerate(targets, 1)
        )

    def save_state(self, filepath: str | Path) -> None:
        """Persist the complete network state in a portable JSON document."""
        path = Path(filepath)
        path.parent.mkdir(parents=True, exist_ok=True)
        state = {
            "version": self.STATE_VERSION,
            "N": self.N,
            "bounds": self.bounds,
            "seed": self.seed,
            "step_count": self.step_count,
            "total_spikes": self.total_spikes,
            "new_synapses_grown": self.new_synapses_grown,
            "synapses_pruned": self.synapses_pruned,
            "previous_spikes": self.previous_spikes,
            "ingested_files": self.ingested_files,
            "next_knowledge_id": self._next_knowledge_id,
            "input_neurons": self.input_neurons,
            "output_neurons": self.output_neurons,
            "learning_rate": self.learning_rate,
            "synapse_decay": self.synapse_decay,
            "prune_threshold": self.prune_threshold,
            "plasticity_window": self.plasticity_window,
            "neurons": [
                {"id": neuron_id, **data}
                for neuron_id, data in self.graph.nodes(data=True)
            ],
            "synapses": [
                {"source": source, "target": target, **data}
                for source, target, data in self.graph.edges(data=True)
            ],
        }
        with path.open("w", encoding="utf-8") as state_file:
            json.dump(state, state_file, indent=2)
            state_file.write("\n")

    @classmethod
    def load_state(cls, filepath: str | Path) -> SpatialBrain:
        """Restore a brain previously written by :meth:`save_state`."""
        with Path(filepath).open(encoding="utf-8") as state_file:
            state = json.load(state_file)
        if state.get("version") != cls.STATE_VERSION:
            raise ValueError(f"Unsupported brain-state version: {state.get('version')!r}")

        brain = cls(
            state["N"],
            tuple(state["bounds"]),
            state.get("seed"),
            _initialize=False,
        )
        for field in (
            "step_count",
            "total_spikes",
            "new_synapses_grown",
            "synapses_pruned",
            "learning_rate",
            "synapse_decay",
            "prune_threshold",
            "plasticity_window",
        ):
            setattr(brain, field, state[field])
        brain.previous_spikes = list(state["previous_spikes"])
        brain.ingested_files = dict(state.get("ingested_files", {}))
        brain._next_knowledge_id = int(state.get("next_knowledge_id", 0))
        brain.input_neurons = list(state["input_neurons"])
        brain.output_neurons = list(state["output_neurons"])

        for neuron in state["neurons"]:
            neuron_data = dict(neuron)
            neuron_id = neuron_data.pop("id")
            neuron_data["position"] = tuple(neuron_data["position"])
            neuron_data.setdefault("label", f"Concept {neuron_id}")
            neuron_data.setdefault("kind", "Concept")
            neuron_data.setdefault("confidence", 0.5)
            neuron_data.setdefault("source_count", 0)
            neuron_data.setdefault("sources", [])
            neuron_data.setdefault("spiking", False)
            neuron_data.setdefault("semantic", False)
            brain.graph.add_node(neuron_id, **neuron_data)
            if neuron_id.startswith("k") and neuron_id[1:].isdigit():
                brain._next_knowledge_id = max(
                    brain._next_knowledge_id, int(neuron_id[1:]) + 1
                )
        for synapse in state["synapses"]:
            synapse_data = dict(synapse)
            source = synapse_data.pop("source")
            target = synapse_data.pop("target")
            synapse_data.setdefault("confidence", 0.5)
            synapse_data.setdefault("source_count", 0)
            synapse_data.setdefault("verified", False)
            brain.graph.add_edge(source, target, **synapse_data)
        return brain
