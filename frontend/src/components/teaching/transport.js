import { createContext, useContext } from 'react';
import {
  askTeacher, confirmMilestone, confirmShown, readProgress, readRun, sendMove,
} from '../../services/teachingApi';

// How the Tutor Agent's page reaches the server. The real page uses the API; the
// teacher's demo (AgentStudio) puts the sandbox behind the same calls, so the demo IS
// the student's page, not a copy of it, and never reaches the real server.
export const API_TRANSPORT = { sendMove, readRun, askTeacher, confirmShown, confirmMilestone, readProgress };

export const TransportContext = createContext(API_TRANSPORT);
export const useTransport = () => useContext(TransportContext);
