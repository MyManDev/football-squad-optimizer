/** The advice service the plan page asks: the build's origin, without a closing slash. */

export const ORIGIN = (import.meta.env.VITE_ADVICE_API_ORIGIN ?? "").replace(/\/$/, "");
