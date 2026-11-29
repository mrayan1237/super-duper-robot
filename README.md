# Spatial Spiking Neural Network

A self-contained Python simulation of a spatial spiking neural network. Neurons
occupy unique positions in a 3D box, transmit spikes through weighted directed
synapses, and grow or prune pathways based on recent co-firing.

## Run

```bash
python -m pip install -r requirements.txt
python train.py
```

The first run creates a new network. Later runs resume it from
`brain_snapshots/brain_state.json`. Each run updates that JSON state and exports
neurons and active synapses as `brain_snapshots/brain_state.obj`, which can be
opened in Blender or another Wavefront OBJ viewer.

The GitHub Actions workflow runs the same training script daily and can also be
started manually from the Actions tab. It commits updated snapshots when the
network state changes.
