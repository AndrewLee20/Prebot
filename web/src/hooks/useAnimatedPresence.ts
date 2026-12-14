import { useEffect, useState } from 'react';

/** Keep the last content mounted for the 200ms exit animation. */
export function useAnimatedPresence<T>(value: T | null) {
  const [retained, setRetained] = useState(value);

  useEffect(() => {
    if (value !== null) {
      setRetained(value);
      return;
    }
    const timer = window.setTimeout(() => setRetained(null), 200);
    return () => window.clearTimeout(timer);
  }, [value]);

  return { content: value ?? retained, isOpen: value !== null };
}
