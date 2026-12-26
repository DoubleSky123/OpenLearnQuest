import { useEffect, useState } from 'react';

/** False at first, true after a moment: for what a fast answer should not show at all. */
export function useLate(ms = 250) {
  const [late, setLate] = useState(false);
  useEffect(() => {
    const wait = setTimeout(() => setLate(true), ms);
    return () => clearTimeout(wait);
  }, [ms]);
  return late;
}
