import { describe, expect, it } from 'vitest';
import { hasCountedExtension, referralOdds } from '../referralOdds';

const logit = (p) => Math.log(p / (1 - p));
const sigmoid = (z) => 1 / (1 + Math.exp(-z));

const model = {
  probabilities: [0.02, 0.02, 0.05, 0.1],
  adjustments: { many_questions: 1.2, questions_unknown: 0.2, extension: 1.3 },
  many_questions_min: 6,
};

const extension = {
  title: 'Timeline extended by 10 business days – following request by parties',
  date: '2026-06-01T12:00:00Z',
};
const remedyExtension = {
  title: 'Timeline extended by 15 business days - following remedy offered by parties',
  date: '2026-06-02T12:00:00Z',
};

describe('referralOdds', () => {
  it('returns the curve for a reference matter (short questionnaire, no extension)', () => {
    const odds = referralOdds(model, { phase_1_estimate: { question_count: 3 } }, 2);
    expect(odds.probability).toBeCloseTo(0.05, 10);
    expect(odds).toMatchObject({ manyQuestions: false, extension: false });
  });

  it('adds the questionnaire term at the threshold', () => {
    const odds = referralOdds(model, { phase_1_estimate: { question_count: 6 } }, 2);
    expect(odds.probability).toBeCloseTo(sigmoid(logit(0.05) + 1.2), 10);
    expect(odds.manyQuestions).toBe(true);
  });

  it('adds the expected questionnaire term while the count is unknown', () => {
    const odds = referralOdds(model, {}, 2);
    expect(odds.probability).toBeCloseTo(sigmoid(logit(0.05) + 0.2), 10);
    expect(odds.manyQuestions).toBe(false);
  });

  it('adds the extension term, combining with the questionnaire term', () => {
    const merger = { phase_1_estimate: { question_count: 12 }, events: [extension] };
    const odds = referralOdds(model, merger, 3);
    expect(odds.probability).toBeCloseTo(sigmoid(logit(0.1) + 1.2 + 1.3), 10);
    expect(odds).toMatchObject({ manyQuestions: true, extension: true });
  });

  it('reuses the last day of the curve past its end', () => {
    const odds = referralOdds(model, { phase_1_estimate: { question_count: 3 } }, 40);
    expect(odds.probability).toBeCloseTo(0.1, 10);
  });

  it('never claims certainty', () => {
    const merger = { phase_1_estimate: { question_count: 12 }, events: [extension] };
    const odds = referralOdds({ ...model, probabilities: [0.9] }, merger, 0);
    expect(odds.probability).toBe(0.99);
  });

  it('reads a file without adjustments as the bare curve', () => {
    const odds = referralOdds({ probabilities: [0.42] }, { events: [extension] }, 0);
    expect(odds).toEqual({ probability: 0.42, manyQuestions: false, extension: false });
  });

  it('returns null without a curve', () => {
    expect(referralOdds(null, {}, 0)).toBeNull();
    expect(referralOdds({ probabilities: [] }, {}, 0)).toBeNull();
  });
});

describe('hasCountedExtension', () => {
  it('counts a party or information-request extension but not a remedy one', () => {
    expect(hasCountedExtension({ events: [extension] })).toBe(true);
    expect(hasCountedExtension({ events: [remedyExtension] })).toBe(false);
    expect(hasCountedExtension({ events: [{ title: 'Merger notified to ACCC' }] })).toBe(false);
    expect(hasCountedExtension({})).toBe(false);
  });
});
