import { useCallback, useEffect, useMemo, useReducer } from 'react';
import { IDLE, openReducer, refusalOf } from './learningPath';
import { createOpener } from './opener';
import { useTransport } from './transport';

/**
 * Opens a unit's lesson, or the placement, where the learner is (learningPath.openReducer
 * holds the state, opener.js sends the requests): a question of the server's or a problem is
 * shown there, and the next page starts with its first screen ready. `onOpened(view)`.
 * `receipt`: from the learning map, the one of the page on screen
 * (teachingApi.lessonBody). `onChanged()`: the suggestion that was pressed is gone, so the page it
 * stood on is read again behind the server's question.
 */
export function useOpenRun(onOpened, receipt = null, onChanged = null) {
  const { sendMove, readRun } = useTransport();
  const [state, send] = useReducer(openReducer, IDLE);
  const requests = useMemo(() => createOpener({ sendMove, readRun }, send), [sendMove, readRun]);
  useEffect(() => () => requests.stop(), [requests]);

  const after = async sent => { if (await sent === 'changed') onChanged?.(); };
  const open = (move, at) => after(requests.open(move, at, receipt, onOpened));
  const choose = chosen => after(requests.choose(chosen, state, receipt, onOpened));
  const retry = () => after(requests.retry(state, onOpened));

  /** Back: whatever was on its way is let go. */
  const close = useCallback(() => {
    requests.stop();
    send({ type: 'closed' });
  }, [requests]);

  /** For a page that sent `body` itself and was refused: true when the server only asks
   * first. Its question is then this state's, like one of `open`. */
  const refused = useCallback((body, err) => {
    const event = refusalOf(err);
    if (event.type !== 'asks') return false;
    send({ type: 'sent', step: { body } });
    send(event);
    return true;
  }, []);

  return { ...state, open, choose, retry, close, refused };
}
