// The teacher's demo of the Tutor Agent (AgentStudio): pure helpers, tested in
// studio.test.js. The demo runs the student's real page against the sandbox
// (POST /api/teaching/admin/preview): every move replays the whole session from
// nothing on a throwaway database, so undo is "one move fewer" and a different
// choice at step k is the same moves up to k, then another.

// What the page sends -> the sandbox's move (the sandbox fills request ids, the
// revision and the instance on screen).
export function moveFromBody(body) {
  if (!body) return null;
  if (!('action' in body)) {
    if (body.intent === 'challenge') return { do: 'challenge', goal: body.goal };
    return { do: body.restart ? 'restart' : 'open' };
  }
  const move = { do: body.action };
  if (body.answer) move.answer = body.answer;
  return move;
}

export const askMove = text => ({ do: 'ask', text: String(text || '').trim().slice(0, 300) });

const ACTION = {
  open: 'Opened the plan', restart: 'Started a new plan', start: 'Pressed Start', help: 'Asked for help',
  accept: 'Accepted the help', decline: 'Said “I’ll fix it myself”', continue: 'Went on', retry: 'Tried again',
  next: 'Pressed Next', skip: 'Skipped', pause: 'Paused', resume: 'Resumed', finish: 'Finished',
  explain: 'Chose to explain', ask: 'Asked a question', later: 'Came back later', challenge: 'Asked for a check',
};

// One move in a teacher's words, for the timeline.
export function moveLabel(move) {
  if (!move) return '';
  if (move.do === 'submit') {
    if (move.pick) return 'Answered “' + move.pick + '”';
    if (move.right !== undefined) return move.right ? (move.order === 'alt' ? 'Answered right (another valid order)' : 'Answered right') : 'Answered wrong';
    if (move.was === 'correct') return 'Answered (own click, right)';
    if (move.was === 'wrong') return 'Answered (own click, wrong)';
    return 'Answered (own click)';
  }
  if (move.do === 'ask') return 'Asked: “' + (move.text || '') + '”';
  if (move.do === 'later') return 'Came back ' + (move.days ?? 1) + ' day' + ((move.days ?? 1) === 1 ? '' : 's') + ' later';
  if (move.do === 'challenge') return 'Asked to check ' + (move.goal || 'a skill');
  return ACTION[move.do] ?? move.do;
}

// Comparing planners (TA6.5 section 9). The original moves after a replay: the accepted
// ones (an answer, an own click or a script's pick, comes back bound to the board it was
// given on) and the rest as they were sent. Another planner replays these; going back to the first one replays them all.
export function keepTrajectory(sent, accepted) {
  return [...(accepted ?? []), ...(sent ?? []).slice((accepted ?? []).length)];
}

// Where a replay left the original moves, in the teacher's words (the server's reason).
export function branchNotice(branch, total) {
  if (!branch) return null;
  return `The original moves fit up to move ${branch.index} of ${total}. `
    + `Move ${branch.index + 1} (${moveLabel(branch.move)}): ${branch.why}`;
}

// What the demo says while the moves on screen are not the teacher's own (TA6.5 section
// 9): where a replay of them under another planner stopped, or that it is one (and went
// on with the move offered where it stopped). The way back stays: going back to the first
// planner replays all of the original moves.
export function originNotice(branch, origin, planner, continued = false) {
  if (!origin) return null;
  if (branch) return branchNotice(branch, origin.moves.length);
  if (origin.planner === planner) return null;
  return `The original ${origin.moves.length} moves were made under another planner; here they are replayed `
    + `under this one, as far as they fit${continued ? ', then the move offered where they stopped' : ''}.`;
}

// The screen after a replay: the last step that went through.
export function lastView(steps) {
  for (let i = (steps?.length ?? 0) - 1; i >= 0; i--) if (steps[i].ok) return steps[i].view;
  return null;
}

// A decision row's tone: what the teacher should notice first.
export function decisionTone(d) {
  if (d.fallback) return 'fallback';
  if (d.model_proposed && d.allowed === false) return 'refused';
  if (d.executor === 'agent') return 'agent';
  return 'rule';
}

// The admin's live list: the newest first, the last `n` unless all are asked for.
export function latestFirst(decisions, n = 12, all = false) {
  const list = [...(decisions ?? [])].reverse();
  return all ? list : list.slice(0, n);
}

// The sandbox behind the student's page (transport.js): a move replays everything
// with that move added; only a move that went through is kept (`commit`). A refused
// move is a 409 for the page, which then re-reads the last screen.
export function sandboxTransport({ moves, steps, progress, replay, commit }) {
  async function play(move) {
    const out = await replay([...moves(), move]);
    const last = out.steps.at(-1);
    if (!last || !last.ok) {
      const err = new Error(last?.refused || 'That is not possible on this screen.');
      err.status = 409;
      throw err;
    }
    commit(out);
    return last;
  }
  return {
    async sendMove(runId, body) {
      return (await play(moveFromBody(body))).view;
    },
    async readRun() {
      return lastView(steps());
    },
    async askTeacher(runId, body) {
      const last = await play(askMove(body.text));
      return { reply: last.reply, view: last.view };
    },
    confirmShown: async () => ({}),          // the sandbox confirms what is on screen itself
    confirmMilestone: async () => ({}),
    readProgress: async () => progress?.() ?? null,     // the sandbox student's own page
  };
}
