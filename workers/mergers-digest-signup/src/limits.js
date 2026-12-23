// A ceiling on confirmation emails a day across everyone, against a spread-out
// flood. Kept well under Resend's free-plan limit of 100 transactional emails a
// day, so a flood can't spend the whole allowance.
//
// Kept in its own module rather than exported from src/index.js because the
// Workers runtime (workerd) rejects non-function named exports on the Worker
// entry module.
export const CONFIRM_DAILY_CAP = 50;
