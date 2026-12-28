import { forOperation, isHomeRejectedProblemEmbedded } from "../problems.ts";
import type { HomeRejectedProblemEmbedded } from "../models.ts";

export type ChangeProblem = HomeRejectedProblemEmbedded;
export const withChangeErrors = forOperation<ChangeProblem>(isHomeRejectedProblemEmbedded);
