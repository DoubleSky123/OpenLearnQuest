import { Component } from 'react';

const BUTTON = 'min-h-[44px] px-5 rounded-full text-[14.5px] font-bold focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600';

/**
 * Around a screen whose code comes on its own. When that did not come (the connection was
 * lost, a new release took the file away) or the screen broke while it was drawn, there is a
 * sentence and a way on instead of a white page. "Try again" loads the whole page: a file
 * that failed is not asked for a second time before that. `onBack`: the way out of it.
 * `inline`: it stands inside a page. Give each screen its own `key`.
 */
export default class ScreenBoundary extends Component {
  constructor(props) { super(props); this.state = { failed: false }; }
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    const { children, onBack, inline = false, text = 'This page didn’t load.' } = this.props;
    if (!this.state.failed) return children;
    return (
      <div className={inline ? '' : 'min-h-screen bg-gray-50 px-5 pt-32'}>
        <div role="alert" className="max-w-md mx-auto bg-white border border-gray-200 rounded-2xl p-7 text-center">
          <p className="mb-5 text-[15px] text-gray-800">{text}</p>
          <div className="flex flex-wrap justify-center gap-2.5">
            <button type="button" onClick={() => window.location.reload()}
              className={`${BUTTON} bg-gradient-to-r from-violet-600 to-indigo-600 text-white`}>Try again</button>
            {onBack && <button type="button" onClick={onBack}
              className={`${BUTTON} bg-white border border-indigo-200 text-indigo-700`}>Back to the learning path</button>}
          </div>
        </div>
      </div>
    );
  }
}
