/** A copy object's shape with every literal widened, so each language may say it its own way. */
export type MessageSchema<T> = {
  [K in keyof T]: T[K] extends (...args: infer A) => string
    ? (...args: A) => string
    : T[K] extends readonly string[]
      ? readonly string[]
      : T[K] extends object
        ? MessageSchema<T[K]>
        : string;
};
