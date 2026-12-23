// A ceiling on confirmation emails a day across everyone, against a spread-out
// flood. Kept well under Resend's free-plan limit of 100 transactional emails a
// day, so a flood can't spend the whole allowance.
//
// Here rather than in index.js because the tests import it, and a number can't be
// a named export of a Worker's entry module (see the exports there).
export const CONFIRM_DAILY_CAP = 50;
