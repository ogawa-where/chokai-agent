import { ApiError } from "../lib/api";

/** 404（他人の id・削除済み）。 */
export function isNotFound(e: unknown): boolean {
  return e instanceof ApiError && e.status === 404;
}
