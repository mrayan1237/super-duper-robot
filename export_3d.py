"""Export a SpatialBrain network as a standard Wavefront OBJ file."""

from pathlib import Path


def export_brain_to_obj(brain, filepath: str | Path = "brain_snapshots/brain_state.obj") -> None:
    """Write neuron coordinates as vertices and active synapses as OBJ lines."""
    path = Path(filepath)
    path.parent.mkdir(parents=True, exist_ok=True)
    neuron_ids = sorted(brain.graph.nodes)
    vertex_indices = {neuron_id: index for index, neuron_id in enumerate(neuron_ids, 1)}

    with path.open("w", encoding="utf-8") as obj_file:
        obj_file.write("# SpatialBrain neuron positions and directed synapses\n")
        for neuron_id in neuron_ids:
            x, y, z = brain.graph.nodes[neuron_id]["position"]
            obj_file.write(f"v {x:.6f} {y:.6f} {z:.6f}\n")
        for source, target in sorted(brain.graph.edges):
            if brain.graph[source][target]["weight"] > brain.prune_threshold:
                obj_file.write(
                    f"l {vertex_indices[source]} {vertex_indices[target]}\n"
                )
