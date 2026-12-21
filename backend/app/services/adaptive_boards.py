"""Identity-preserving diagrams for the adaptive micro-lessons.

The ordinary tutor trace intentionally represents nodes by their human-readable
labels. A clickable board needs the heap identities (two equal values can be
different nodes). Keep the adapter here, next to the lesson bank. Only trusted
lesson snippets go to the interpreter, never a client-provided program.
"""
from __future__ import annotations

from string import ascii_lowercase

from . import pseudo_exec as px


def _target(ref: px.Ref | None) -> str | None:
    return None if ref is None else ascii_lowercase[ref.id - 1]


def board(values: tuple[int, ...], *steps: str, mask: str | None = None) -> dict:
    """Execute exactly the supplied prefix of a small linked-list program."""
    heap = {}
    env = {"head": px._build_list(heap, values)}
    if steps:
        program = px.parse(list(steps))
        px._static_check(program, {"head"}, px.NODE_FUNCS)
        px._Machine(heap, program, px.NODE_FUNCS).call(env)
    nodes = []
    for i, n in heap.items():
        key = ascii_lowercase[i - 1]
        if n.freed:
            raise ValueError("These lessons stop before free().")
        nodes.append({"id": key, "value": n.value, "next": "?" if key == mask else _target(n.next)})
    return {"nodes": nodes, "pointers": {name: _target(ref) for name, ref in env.items()}}
