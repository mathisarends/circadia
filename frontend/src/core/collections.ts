export function lowestBy<T>(items: readonly T[], score: (item: T) => number): T | undefined {
  let lowest: T | undefined;
  let lowestScore = Infinity;
  for (const item of items) {
    const itemScore = score(item);
    if (lowest !== undefined && itemScore >= lowestScore) continue;
    lowest = item;
    lowestScore = itemScore;
  }
  return lowest;
}

export const highestBy = <T>(items: readonly T[], score: (item: T) => number) =>
  lowestBy(items, (item) => -score(item));

export function pick<T extends object, K extends keyof T>(source: T, keys: readonly K[]): Pick<T, K> {
  const present = keys.filter((key) => source[key] !== undefined);
  return Object.fromEntries(present.map((key) => [key, source[key]])) as Pick<T, K>;
}

export const isSame = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

export function removeFrom<T>(list: T[], item: T) {
  const index = list.indexOf(item);
  if (index >= 0) list.splice(index, 1);
}

export const sortedById = <T extends { id: string }>(items: readonly T[]) =>
  [...items].sort((a, b) => (a.id < b.id ? -1 : 1));

export const newId = (prefix: string) =>
  `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
