export const clamp = (value: number, low: number, high: number) => Math.min(high, Math.max(low, value));

export const sum = (numbers: readonly number[]) => numbers.reduce((total, number) => total + number, 0);

export const roundToMillimeter = (value: number) => Math.round(value * 1000) / 1000;
export const roundToCentimeter = (value: number) => Math.round(value * 100) / 100;
export const roundToTenCentimeters = (value: number) => Math.round(value * 10) / 10;
