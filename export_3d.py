"""Export labeled SpatialBrain neurons and weighted synapses as a solid OBJ mesh."""

from __future__ import annotations

import math
from pathlib import Path


MARKERS = {
    "Concept": (
        [(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)],
        [(1, 3, 4, 2), (5, 6, 8, 7), (1, 2, 6, 5),
         (3, 7, 8, 4), (1, 5, 7, 3), (2, 4, 8, 6)],
    ),
    "Axiom": (
        [(1, 1, 1), (-1, -1, 1), (-1, 1, -1), (1, -1, -1)],
        [(1, 2, 3), (1, 4, 2), (1, 3, 4), (2, 4, 3)],
    ),
    "Theorem": (
        [(1, 0, 0), (-1, 0, 0), (0, 1, 0),
         (0, -1, 0), (0, 0, 1), (0, 0, -1)],
        [(1, 3, 5), (3, 2, 5), (2, 4, 5), (4, 1, 5),
         (3, 1, 6), (2, 3, 6), (4, 2, 6), (1, 4, 6)],
    ),
}


def _append_tube(
    vertices: list[tuple[float, float, float]],
    faces: list[tuple[int, ...]],
    start: tuple[float, float, float],
    end: tuple[float, float, float],
    radius: float,
) -> None:
    direction = tuple(end[index] - start[index] for index in range(3))
    length = math.sqrt(sum(component * component for component in direction))
    if length <= 1e-10:
        return
    axis = tuple(component / length for component in direction)
    helper = (0.0, 0.0, 1.0) if abs(axis[2]) < 0.9 else (0.0, 1.0, 0.0)
    first = (
        axis[1] * helper[2] - axis[2] * helper[1],
        axis[2] * helper[0] - axis[0] * helper[2],
        axis[0] * helper[1] - axis[1] * helper[0],
    )
    norm = math.sqrt(sum(component * component for component in first))
    first = tuple(component / norm for component in first)
    second = (
        axis[1] * first[2] - axis[2] * first[1],
        axis[2] * first[0] - axis[0] * first[2],
        axis[0] * first[1] - axis[1] * first[0],
    )
    base = len(vertices) + 1
    sides = 6
    for point in (start, end):
        for side in range(sides):
            angle = 2.0 * math.pi * side / sides
            offset = tuple(
                radius * (math.cos(angle) * first[index] + math.sin(angle) * second[index])
                for index in range(3)
            )
            vertices.append(tuple(point[index] + offset[index] for index in range(3)))
    faces.append(tuple(base + side for side in reversed(range(sides))))
    faces.append(tuple(base + sides + side for side in range(sides)))
    for side in range(sides):
        following = (side + 1) % sides
        faces.append((
            base + side,
            base + following,
            base + sides + following,
            base + sides + side,
        ))


def export_brain_to_obj(
    brain, filepath: str | Path = "brain_snapshots/brain_state.obj"
) -> None:
    """Write closed polyhedral neuron markers and weighted closed synapse tubes."""
    path = Path(filepath)
    path.parent.mkdir(parents=True, exist_ok=True)
    vertices: list[tuple[float, float, float]] = []
    sections: dict[str, list[str]] = {
        "Concept_markers": [],
        "Axiom_markers": [],
        "Theorem_markers": [],
        "Synapse_tubes": [],
    }

    for neuron_id in sorted(brain.graph.nodes):
        data = brain.graph.nodes[neuron_id]
        kind = data.get("kind", "Concept")
        kind = kind if kind in MARKERS else "Concept"
        marker_vertices, marker_faces = MARKERS[kind]
        center = data["position"]
        radius = 0.11 if kind == "Concept" else 0.16
        base = len(vertices) + 1
        vertices.extend(
            tuple(center[axis] + radius * point[axis] for axis in range(3))
            for point in marker_vertices
        )
        sections[f"{kind}_markers"].extend(
            "f " + " ".join(str(base + index - 1) for index in face) + "\n"
            for face in marker_faces
        )

    for source, target, edge in sorted(brain.graph.edges(data=True)):
        if float(edge.get("weight", 0.0)) <= brain.prune_threshold:
            continue
        tube_vertices: list[tuple[float, float, float]] = []
        tube_faces: list[tuple[int, ...]] = []
        weight = float(edge.get("weight", 0.1))
        radius = min(0.055, 0.012 + 0.008 * math.sqrt(max(weight, 0.0)))
        _append_tube(
            tube_vertices,
            tube_faces,
            tuple(brain.graph.nodes[source]["position"]),
            tuple(brain.graph.nodes[target]["position"]),
            radius,
        )
        base = len(vertices) + 1
        vertices.extend(tube_vertices)
        sections["Synapse_tubes"].extend(
            "f " + " ".join(str(base + index - 1) for index in face) + "\n"
            for face in tube_faces
        )

    with path.open("w", encoding="utf-8") as obj_file:
        obj_file.write("# SpatialBrain solid markers and weight-scaled synapse tubes\n")
        for vertex in vertices:
            obj_file.write("v {:.6f} {:.6f} {:.6f}\n".format(*vertex))
        for section, faces in sections.items():
            if faces:
                obj_file.write(f"g {section}\n")
                obj_file.writelines(faces)
