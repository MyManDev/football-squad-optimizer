/** The game's chips and the two halves of the season it hands them out in, as the contract names them. */
export const CHIP_NAMES = ["wildcard", "freehit", "bboost", "3xc"] as const;

export const CHIP_HALVES = ["first_half", "second_half"] as const;

export type ChipName = (typeof CHIP_NAMES)[number];
