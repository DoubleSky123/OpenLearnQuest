import { actionBody, agreedBody, endsBy } from '../../services/teachingApi';
import { beginWith, refusalOf, stepOf } from './learningPath';

/**
 * The requests that open a unit's lesson or the placement, one at a time (useOpenRun is the
 * hook around them). `send(event)` tells learningPath.openReducer what became of each,
 * `onOpened(view)` gets what was opened. A step is { run, body, begin }: without a run it
 * opens one, with a run it is that run's first move. Each of them ends with 'changed' when the
 * suggestion that was pressed is gone: the page it stood on is out of date.
 */
export function createOpener({ sendMove, readRun }, send) {
  let flight = null;

  async function go(step, onOpened) {
    const controller = new AbortController();
    flight = controller;
    const signal = () => endsBy(controller.signal, 20000);
    let run = step.run;
    let gone = false;
    try {
      let view = null;
      if (!run) {
        view = await sendMove(null, step.body, signal());
        const first = beginWith(view, step.begin);
        if (first && !controller.signal.aborted) {
          run = view.run_id;
          step = { run, body: actionBody(view, first) };
          send({ type: 'went_on', step });
        }
      }
      if (run) view = await sendMove(run, step.body, signal());
      if (controller.signal.aborted) return;
      send({ type: 'closed' });
      onOpened(view);
    } catch (err) {
      if (controller.signal.aborted) return;
      // the first move came too late (another window moved on): the run as it stands now
      const stale = run && [409, 422].includes(err.status) && await readRun(run, signal()).catch(() => null);
      if (controller.signal.aborted) return;
      if (stale) {
        send({ type: 'closed' });
        onOpened(stale);
      } else {
        const event = refusalOf(err);
        gone = !!event.asks?.moves;
        send(event);
      }
    } finally {
      if (flight === controller) flight = null;
    }
    return gone ? 'changed' : undefined;
  }

  return {
    /** `{ do: 'lesson', operation }` or `{ do: 'placement', begin }`; `at`: what was pressed. */
    open(move, at, receipt, onOpened) {
      if (flight) return undefined;
      const step = stepOf(move, receipt);
      send({ type: 'sent', at, step });
      return go(step, onOpened);
    },

    /** The question's two choices (`state`: the reducer's). `go`: yes, the same request with
     * what the server says to send. `stay`: the move that goes on with the work under way. When a
     * suggestion was gone the choices are moves of their own: `chosen` is one's place among them. */
    choose(chosen, { asks, asked }, receipt, onOpened) {
      if (flight) return undefined;
      const step = asks.moves ? stepOf(asks.moves[chosen], receipt)
        : chosen === 'stay' ? stepOf(asks.stay, receipt)
        : { begin: asked.begin, body: agreedBody(asked.body, asks.go.send) };
      send({ type: 'sent', chosen, step });
      return go(step, onOpened);
    },

    /** The same request again. */
    retry({ failed, step }, onOpened) {
      if (flight || !failed) return undefined;
      send({ type: 'retried' });
      return go(step, onOpened);
    },

    /** Whatever is on its way is let go: its answer opens nothing. */
    stop() {
      flight?.abort();
      flight = null;
    },
  };
}
