import { useState } from 'react';
import ControllerStudio from './ControllerStudio';
import AgentStudio from './teaching/AgentStudio';

// The local teacher demo (backend/lab_demo.py, loopback only): the starting-point lab's
// controller and the Tutor Agent's sandbox, a tab each. Synthetic students only; no
// account, no real database, no model.
async function post(url, body) {
  const response = await fetch(url, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body), credentials: 'omit',
  });
  if (!response.ok) throw new Error('Could not replay that step. Undo or restart the demo.');
  return response.json();
}

const preview = moves => post('/preview', { moves });
const sandbox = {
  sandbox: async () => {
    const response = await fetch('/teaching/sandbox', { credentials: 'omit' });
    if (!response.ok) throw new Error('The Tutor Agent demo is not available.');
    return response.json();
  },
  preview: body => post('/teaching/preview', body),
};

export default function DemoTabs() {
  const [tab, setTab] = useState('agent');
  return (
    <>
      <nav className="flex gap-2 bg-slate-900 px-4 py-2" aria-label="Demos">
        {[['agent', 'Tutor Agent'], ['lab', 'Starting-point lab']].map(([id, label]) =>
          <button key={id} aria-pressed={tab === id} onClick={() => setTab(id)}
            className={'rounded-lg px-3 py-1.5 text-sm font-semibold ' + (tab === id ? 'bg-white text-slate-900' : 'text-slate-200')}>
            {label}
          </button>)}
      </nav>
      {tab === 'agent' ? <AgentStudio api={sandbox} /> : <ControllerStudio preview={preview} />}
    </>
  );
}

