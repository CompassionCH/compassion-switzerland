/* Copyright 2026 Compassion CH
   License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl). */

/**
 * Result of a call to the server, or null when it fails. The error is shown as
 * usual, but the component stays: an error thrown while a form opens would keep the
 * whole form closed.
 */
export function readOrReport(call) {
  return call.catch((error) => {
    Promise.reject(error);
    return null;
  });
}
