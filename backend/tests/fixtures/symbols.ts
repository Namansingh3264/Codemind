export function twice(value: number): number {
  return value * 2;
}

export class Counter {
  increment(value: number): number {
    return value + 1;
  }
}

export const identity = <T>(value: T): T => value;
