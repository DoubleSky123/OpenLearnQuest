/**
 * Correct execution of the static fill-blank templates. Each node has a stable
 * ID within this question, independent of its value or current position. Keep
 * the heap separate from the path starting at head: allocation, unlinking and
 * freeing are three different events.
 */
function snapshot(nodes, pointers, note) {
  const path = [];
  for (let id = pointers.head; id != null && !nodes[id].freed; id = nodes[id].next) {
    path.push(id);
  }
  const cursor = path.indexOf(pointers.curr);
  return {
    nodes: nodes.map(n => ({ ...n })), pointers: { ...pointers }, path, note,
    values: path.map(id => nodes[id].value),
    cursor: cursor < 0 ? null : cursor,
  };
}

export function initialStep(values) {
  const nodes = values.map((value, id) => ({
    id, value, next: id + 1 < values.length ? id + 1 : null,
  }));
  return snapshot(nodes, { head: nodes.length ? 0 : null }, 'Initial list');
}

/**
 * One state per completed pseudocode line. The hint walkthrough can additionally
 * pause on intermediate nodes during traversal. For unsupported operations, or
 * inputs outside a template's preconditions, fall back to the outcome view.
 */
export function computeStepStates(operation, initialValues, value, position, { walk = false } = {}) {
  const { nodes, pointers: p } = initialStep(initialValues ?? []);
  const steps = [];
  const save = note => steps.push(snapshot(nodes, p, note));
  const last = nodes.length - 1;

  function create() {
    p.newNode = nodes.length;
    nodes.push({ id: p.newNode, value, next: null });
    save(`Created ${value}. It is separate from the list.`);
  }

  function traverse(stop) {
    p.curr = p.head;
    save('curr starts at head.');
    while (p.curr !== stop) {
      p.curr = nodes[p.curr].next;
      if (walk && p.curr !== stop) save('Move curr one node forward.');
    }
    save(`curr stops at index ${stop}.`);
  }

  function release() {
    nodes[p.temp].freed = true;
    save('The node held by temp has been freed.');
  }

  switch (operation) {
    case 'insertIntoEmpty':
    case 'insertAtHead':
      if (value == null || (operation === 'insertIntoEmpty' && nodes.length)) return null;
      create();
      if (operation === 'insertAtHead') {
        nodes[p.newNode].next = p.head;
        save('The new node points to the old head. head has not moved.');
      }
      p.head = p.newNode;
      save('head now points to the new node.');
      break;

    case 'insertAtTail':
    case 'insertAtPosition': {
      const slot = operation === 'insertAtTail' ? nodes.length : position;
      if (value == null || !Number.isInteger(slot) || slot < 1 || slot > nodes.length) return null;
      traverse(slot - 1);
      create();
      if (operation === 'insertAtPosition') {
        nodes[p.newNode].next = nodes[p.curr].next;
        save('newNode copied the link. curr.next is unchanged.');
      }
      nodes[p.curr].next = p.newNode;
      save('curr.next now points to the new node. curr stayed in place.');
      break;
    }

    case 'removeAtHead':
      if (p.head === null) return null;
      p.temp = p.head;
      save('temp and head point to the same node.');
      p.head = nodes[p.head].next;
      save('head moved. temp still holds the old first node.');
      release();
      break;

    case 'removeAtTail':
    case 'removeAtPosition': {
      const slot = operation === 'removeAtTail' ? last : position;
      if (!Number.isInteger(slot) || slot < 1 || slot > last) return null;
      traverse(slot - 1);
      p.temp = nodes[p.curr].next;
      save('temp points to the node after curr.');
      nodes[p.curr].next = nodes[p.temp].next;
      save('The node held by temp is unlinked but still allocated.');
      release();
      break;
    }

    case 'deleteEntireList':
      if (p.head === null) return null;
      p.curr = p.head;
      save('curr starts at head.');
      for (const node of nodes) node.freed = true;
      p.curr = p.temp = null;
      save('Every node was freed. head still points to freed memory.');
      p.head = null;
      save('head is now NULL.');
      break;

    default:
      return null;
  }
  return steps;
}

// Never read a freed node's next. Duplicate values are distinguished by their
// stable labels even after a node is moved or unlinked.
export function nodeLabel(state, id) {
  if (id == null) return 'NULL';
  const node = state.nodes[id];
  const repeated = state.nodes.some(n => n.id !== id && n.value === node.value);
  const name = repeated ? `${node.value} (${String.fromCharCode(65 + id)})` : String(node.value);
  return node.freed ? `${name} (freed)` : name;
}

export function detachedNodes(state) {
  return state.nodes.filter(n => !n.freed && !state.path.includes(n.id));
}

export function describeStep(state) {
  const chain = [...state.values.map((_, i) => nodeLabel(state, state.path[i])), 'NULL'];
  const head = state.path.length ? chain.join(' → ') : nodeLabel(state, state.pointers.head);
  const variables = Object.entries(state.pointers)
    .filter(([name]) => name !== 'head')
    .map(([name, id]) => `${name} → ${nodeLabel(state, id)}`);
  const detached = detachedNodes(state)
    .map(n => `outside the head chain: ${nodeLabel(state, n.id)} → ${nodeLabel(state, n.next)}`);
  return [`head → ${head}`, ...variables, ...detached].join('; ');
}
