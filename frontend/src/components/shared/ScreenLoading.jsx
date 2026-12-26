import { useLate } from './useLate';

/** The place of a screen that is still on its way (its code, or the server's answer). */
export default function ScreenLoading() {
  const late = useLate();
  return (
    <div role="status" className="min-h-screen bg-gray-50 pt-40 text-center font-semibold text-gray-500">
      <span className={late ? undefined : 'sr-only'}>Loading…</span>
    </div>
  );
}
