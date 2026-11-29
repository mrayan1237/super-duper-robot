"""Train the spatial brain on repeatable byte patterns and export its state."""

from pathlib import Path

from brain_engine import SpatialBrain
from export_3d import export_brain_to_obj


SNAPSHOT_DIR = Path("brain_snapshots")
STATE_PATH = SNAPSHOT_DIR / "brain_state.json"
MODEL_PATH = SNAPSHOT_DIR / "brain_state.obj"


def train() -> SpatialBrain:
    if STATE_PATH.exists():
        brain = SpatialBrain.load_state(STATE_PATH)
    else:
        brain = SpatialBrain()

    grown_before = brain.new_synapses_grown
    pruned_before = brain.synapses_pruned
    patterns = (b"SPATIAL BRAIN", b"LEARN PATHWAYS", b"SPIKING NETWORK")

    for pattern in patterns:
        for byte in pattern:
            active_bits = [
                brain.input_neurons[bit]
                for bit in range(8)
                if byte & (1 << (7 - bit))
            ]
            brain.step(active_bits)
            for _ in range(3):
                brain.step()

    brain.save_state(STATE_PATH)
    export_brain_to_obj(brain, MODEL_PATH)

    print(f"Total neurons: {brain.graph.number_of_nodes()}")
    print(f"Total spikes fired: {brain.total_spikes}")
    print(f"New synapses grown this run: {brain.new_synapses_grown - grown_before}")
    print(f"Synapses pruned this run: {brain.synapses_pruned - pruned_before}")
    print(f"Active synapses: {brain.graph.number_of_edges()}")
    print(f"Saved state: {STATE_PATH}")
    print(f"Exported model: {MODEL_PATH}")
    return brain


if __name__ == "__main__":
    train()
