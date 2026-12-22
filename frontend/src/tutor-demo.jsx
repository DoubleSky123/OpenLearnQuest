import { createRoot } from 'react-dom/client';
import './index.css';
import ControllerStudio from './components/ControllerStudio';

async function preview(moves) {
  const response = await fetch('/preview', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ moves }), credentials: 'omit',
  });
  if (!response.ok) throw new Error('Could not replay that step. Undo or restart the demo.');
  return response.json();
}

createRoot(document.getElementById('root')).render(<ControllerStudio preview={preview}/>);
