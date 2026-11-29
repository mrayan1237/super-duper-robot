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

        self.previous_spikes = fired
        self.total_spikes += len(fired)
        self.step_count += 1
        return fired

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
        brain.input_neurons = list(state["input_neurons"])
        brain.output_neurons = list(state["output_neurons"])

        for neuron in state["neurons"]:
            neuron_data = dict(neuron)
            neuron_id = neuron_data.pop("id")
            neuron_data["position"] = tuple(neuron_data["position"])
            brain.graph.add_node(neuron_id, **neuron_data)
        for synapse in state["synapses"]:
            synapse_data = dict(synapse)
            source = synapse_data.pop("source")
            target = synapse_data.pop("target")
            brain.graph.add_edge(source, target, **synapse_data)
        return brain
