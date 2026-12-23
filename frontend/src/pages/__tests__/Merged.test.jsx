import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { MemoryRouter, Route, Routes } from 'react-router';
import { HelmetProvider } from 'react-helmet-async';
import Merged from '../Merged';
import { TrackingProvider } from '../../context/TrackingContext';
import { dataCache } from '../../utils/dataCache';

// The page draws whatever merged.json says it is: the figures and the
// sentences are both generated (scripts/generate/static_data/outputs/
// merged.py), so these tests are about the deck's *behaviour* — scoring,
// revealing, the reader's own card, and the accessibility the card format
// makes easy to get wrong — rather than about any particular number.

function ok(json) {
  return { ok: true, status: 200, json: () => Promise.resolve(json) };
}

const fixture = {
  year: 2026,
  as_at: '2026-11-27',
  complete: false,
  coverage: 'Figures cover 1 January to 27 November 2026; the year is not over.',
  share_text: '{matters} mergers. {refused} refused.\nI got {score} out of {total} on Australia Merged {year}\nhttps://mergers.fyi/merged',
  score_lines: { 0: 'None of them.', 1: 'One of three.', 2: 'Two of three.', 3: 'All three.' },
  quiz_total: 3,
  facts: { volume: { matters: 896 }, outcomes: { refused: [{ merger_id: 'MN-1' }] } },
  cards: [
    {
      id: 'opening',
      kind: 'opening',
      index: 1,
      tone: 'primary',
      eyebrow: '2026 year in review',
      heading: 'Australia Merged',
      lede: 'Year one. **896 deals** went to the ACCC.',
      body: ['Almost.'],
    },
    {
      id: 'months',
      kind: 'months',
      index: 2,
      tone: 'surface',
      eyebrow: 'The shape of the year',
      heading: 'January was a trickle.',
      coda: 'But 1 came back.',
      coda_merger_id: 'MN-00002',
      months: [
        { month: 1, label: 'Jan', name: 'January', count: 37, partial: false },
        { month: 11, label: 'Nov', name: 'November', count: 45, partial: true },
      ],
      body: [],
    },
    {
      id: 'quiz-weekday',
      kind: 'quiz',
      index: 3,
      tone: 'tertiary-container',
      eyebrow: 'Guess · 1 of 3',
      question: 'One day, 13 matters landed at once. What day of the week was it?',
      options: [
        { key: 'Monday', label: 'Monday' },
        { key: 'Tuesday', label: 'Tuesday' },
        { key: 'Wednesday', label: 'Wednesday' },
        { key: 'Thursday', label: 'Thursday' },
        { key: 'Friday', label: 'Friday' },
        { key: 'Saturday', label: 'Saturday' },
        { key: 'Sunday', label: 'Sunday' },
      ],
      answer: 'Friday',
      answer_fill: 'navy',
      body: ['**Friday 14 August.** Fridays took 217 filings.'],
      weekdays: [
        { day: 'Monday', short: 'Mon', count: 139, weekend: false },
        { day: 'Friday', short: 'Fri', count: 217, weekend: false },
        { day: 'Sunday', short: 'Sun', count: 5, weekend: true },
      ],
    },
    {
      id: 'verdict',
      kind: 'stat',
      index: 4,
      tone: 'cleared',
      glyph: 'Approved',
      eyebrow: 'The verdict',
      stat: 99.7,
      stat_suffix: '%',
      heading: 'of decided notifications ended in clearance',
      body: ['**95.1%** of waiver applications were granted, [Alpha](/mergers/MN-00001) among them.'],
      coda: 'Almost.',
    },
    {
      id: 'quiz-one',
      kind: 'quiz',
      index: 5,
      tone: 'surface',
      eyebrow: 'Guess · 2 of 3',
      question: 'Which review took the longest?',
      options: [
        { key: 'MN-1', label: 'Ampol' },
        { key: 'MN-2', label: 'Coles' },
        { key: 'MN-3', label: 'MicroStar' },
      ],
      answer: 'MN-1',
      body: ['**Ampol: 147 business days.**'],
    },
    {
      id: 'quiz-two',
      kind: 'quiz',
      index: 6,
      tone: 'surface',
      eyebrow: 'Guess · 3 of 3',
      question: 'Who turned up most?',
      options: [
        { key: 'coles', label: 'Coles Group' },
        { key: 'avc', label: 'Australian Venue Co' },
        { key: 'blackstone', label: 'Blackstone' },
      ],
      answer: 'coles',
      body: ['**Coles Group: 21 matters.**'],
    },
    {
      id: 'your-year',
      kind: 'personal',
      index: 7,
      tone: 'tertiary-container',
      eyebrow: 'Your year',
      heading: 'You followed {followed} this year.',
      body: ['Keep it up.'],
      industries_line: 'You followed {industries}: {names}.',
      empty_heading: "You didn't follow any matters this year.",
      empty_body: "There's always next year - [learn how here](/faq).",
    },
    {
      id: 'closing',
      kind: 'closing',
      index: 8,
      tone: 'primary',
      eyebrow: 'That was year one',
      heading: '896 matters',
      figures: [{ value: 99.3, suffix: '%', label: 'cleared' }],
      lede: 'See you in 2027.',
      share_label: 'Share your result',
      copy_label: 'Copy your result',
    },
  ],
};

function renderMerged() {
  return render(
    <HelmetProvider>
      <MemoryRouter>
        <TrackingProvider>
          <Merged />
        </TrackingProvider>
      </MemoryRouter>
    </HelmetProvider>,
  );
}

describe('Australia Merged', () => {
  beforeEach(() => {
    dataCache.clear?.();
    localStorage.clear();
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => Promise.resolve(ok(fixture)));
    // jsdom has neither, and the deck uses both to move between cards.
    window.IntersectionObserver = class {
      observe() {}
      disconnect() {}
    };
    Element.prototype.scrollIntoView = vi.fn();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    document.documentElement.classList.remove('merged-snap');
  });

  it('draws a card for everything merged.json lists', async () => {
    renderMerged();
    expect(await screen.findByText('Australia Merged')).toBeInTheDocument();
    expect(document.querySelectorAll('[data-card]')).toHaveLength(fixture.cards.length);
  });

  it('renders a generated sentence as markdown rather than literal asterisks', async () => {
    renderMerged();
    expect(await screen.findByText('896 deals')).toBeInTheDocument();
    expect(screen.queryByText(/\*\*/)).not.toBeInTheDocument();
  });

  // --- accessibility the card format makes easy to get wrong ---------------

  it('gives the whole deck one h1 and every card its own h2', async () => {
    renderMerged();
    await screen.findByText('Australia Merged');
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
    // Every card bar the reveal-before-reveal has a visible heading.
    expect(screen.getAllByRole('heading', { level: 2 }).length).toBeGreaterThanOrEqual(5);
  });

  it('pairs the monthly chart with a data table, and says which month is short', async () => {
    renderMerged();
    await screen.findByText('Australia Merged');
    const table = screen.getByRole('table', { name: /Matters filed per month/i });
    expect(within(table).getByRole('row', { name: /January 2026 37/ })).toBeInTheDocument();
    expect(within(table).getByRole('row', { name: /November 2026 45 \(month incomplete\)/ }))
      .toBeInTheDocument();
  });

  it('stacks the estimated undecided waivers on a month, shaded, and says so in the table', async () => {
    const estimated = {
      ...fixture,
      cards: fixture.cards.map((card) =>
        card.id === 'months'
          ? {
              ...card,
              months: [
                { month: 10, label: 'Oct', name: 'October', count: 116, estimated: 3, partial: false },
                { month: 11, label: 'Nov', name: 'November', count: 60, estimated: 64, partial: true },
              ],
            }
          : card,
      ),
    };
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => Promise.resolve(ok(estimated)));
    renderMerged();
    await screen.findByText('Australia Merged');

    // Two shaded caps, one per month with an estimate; no label on the chart.
    expect(document.querySelectorAll('[data-part="estimate"]')).toHaveLength(2);
    const table = screen.getByRole('table', { name: /Matters filed per month/i });
    expect(within(table).getByRole('row', {
      name: /November 2026 60, plus about 64 waivers not yet decided \(month incomplete\)/,
    })).toBeInTheDocument();
    expect(within(table).getByRole('row', { name: /October 2026 116, plus about 3/ }))
      .toBeInTheDocument();
  });

  it('puts the week behind the busiest day, once it has been guessed', async () => {
    renderMerged();
    await screen.findByText('Australia Merged');
    // Held back with the answer: the tallest bar is the answer.
    expect(screen.queryByRole('table', { name: /day of the week/i })).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Friday' }));
    const table = screen.getByRole('table', { name: /day of the week/i });
    expect(within(table).getByRole('row', { name: /Monday 139/ })).toBeInTheDocument();
    // A weekend day is a sliver on the chart but an exact number in the table.
    expect(within(table).getByRole('row', { name: /Sunday 5/ })).toBeInTheDocument();
  });

  it('closes a card with its coda, after the body rather than before it', async () => {
    renderMerged();
    await screen.findByText('Australia Merged');
    const verdict = document.querySelectorAll('[data-card]')[3];
    const text = verdict.textContent;
    expect(text).toContain('Almost.');
    // "Almost." is the turn after the reassurance, so it has to follow it.
    expect(text.indexOf('95.1%')).toBeLessThan(text.indexOf('Almost.'));
  });

  it('links a matter named in a sentence to its page', async () => {
    renderMerged();
    await screen.findByText('Australia Merged');
    // The name carries the new-tab note, so match the start of it.
    expect(screen.getByRole('link', { name: /^Alpha/ })).toHaveAttribute(
      'href',
      '/mergers/MN-00001',
    );
  });

  it('opens every link beside the deck rather than over it', async () => {
    renderMerged();
    await screen.findByText('Australia Merged');
    const links = screen.getAllByRole('link');
    expect(links.length).toBeGreaterThan(0);
    for (const link of links) {
      // A reader is partway through a deck that is not in the URL: answers
      // are state and the card number is written with replaceState, so
      // leaving the page spends all of it and Back cannot bring it back.
      expect(link, link.textContent).toHaveAttribute('target', '_blank');
      expect(link, link.textContent).toHaveAttribute('rel', 'noopener noreferrer');
      expect(link.textContent).toMatch(/\(opens in a new tab\)$/);
    }
  });

  it('links a coda that names a matter', async () => {
    renderMerged();
    await screen.findByText('Australia Merged');
    expect(screen.getByRole('link', { name: /^But 1 came back\./ })).toHaveAttribute(
      'href',
      '/mergers/MN-00002',
    );
  });

  it('puts the card in the URL without navigating the router', async () => {
    // The deck only rewrites a URL that is its own, so the browser has to be
    // on one. (MemoryRouter leaves jsdom's own location at "/".)
    window.history.replaceState({}, '', '/merged');
    renderMerged();
    await screen.findByText('Australia Merged');
    // A router navigation would be a pathname change, which ScrollToTop
    // answers by scrolling to the top — and the deck would walk itself back
    // to the first card. The URL is written with replaceState instead.
    const replace = vi.spyOn(window.history, 'replaceState');
    await userEvent.click(screen.getByRole('button', { name: 'Next card' }));
    expect(replace).toHaveBeenCalledWith(expect.anything(), '', '/merged/2');
  });

  it("leaves a URL that is not the deck's alone", async () => {
    window.history.replaceState({}, '', '/mergers/MN-00001');
    renderMerged();
    await screen.findByText('Australia Merged');
    const replace = vi.spyOn(window.history, 'replaceState');
    await userEvent.click(screen.getByRole('button', { name: 'Next card' }));
    // Following a merger link off the deck must not be undone by it.
    expect(replace).not.toHaveBeenCalled();
  });

  it('marks every card as a snap target', async () => {
    renderMerged();
    await screen.findByText('Australia Merged');
    for (const card of document.querySelectorAll('[data-card]')) {
      expect(card.className).toContain('snap-start');
    }
  });

  it('leaves the document unsnapped once the deck unmounts', async () => {
    const { unmount } = renderMerged();
    await screen.findByText('Australia Merged');
    // Applied once there are cards to snap through, which is after the fetch,
    // not on mount — the teaser has no deck and gets no snapping.
    await waitFor(() =>
      expect(document.documentElement.classList.contains('merged-snap')).toBe(true),
    );
    unmount();
    expect(document.documentElement.classList.contains('merged-snap')).toBe(false);
  });

  // --- the reveal ----------------------------------------------------------

  it('holds an answer back until the question is answered', async () => {
    renderMerged();
    await screen.findByText('Australia Merged');
    expect(screen.queryByText('Friday 14 August.')).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Friday' }));
    expect(screen.getByText('Friday 14 August.')).toBeInTheDocument();
  });

  // --- the quiz ------------------------------------------------------------

  it('scores a right answer and shows the reveal', async () => {
    renderMerged();
    await screen.findByText('Australia Merged');
    expect(screen.getByRole('img', { name: 'Score: 0 of 3' })).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Ampol' }));
    expect(screen.getByRole('img', { name: 'Score: 1 of 3' })).toBeInTheDocument();
    expect(screen.getByText('Correct')).toBeInTheDocument();
    expect(screen.getByText('Ampol: 147 business days.')).toBeInTheDocument();
  });

  it('scores a wrong answer without hiding which one was right', async () => {
    renderMerged();
    await screen.findByText('Australia Merged');

    await userEvent.click(screen.getByRole('button', { name: 'Coles' }));
    expect(screen.getByRole('img', { name: 'Score: 0 of 3' })).toBeInTheDocument();
    expect(screen.getByText('Not quite')).toBeInTheDocument();
    // The card collapses to the pick, so what teaches the answer is the
    // reveal, which names it in its first words.
    expect(screen.getByText('Ampol: 147 business days.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Ampol' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'MicroStar' })).not.toBeInTheDocument();
  });

  it("collapses a long option list to the reader's own pick", async () => {
    renderMerged();
    await screen.findByText('Australia Merged');
    // Seven days are a lot of dead pills to leave above the reveal.
    expect(screen.getByRole('button', { name: 'Wednesday' })).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Monday' }));

    expect(screen.getByRole('button', { name: 'Monday' })).toBeInTheDocument();
    for (const day of ['Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']) {
      expect(screen.queryByRole('button', { name: day })).not.toBeInTheDocument();
    }
    // What the pills stop saying, the reveal still says.
    expect(screen.getByText('Friday 14 August.')).toBeInTheDocument();
  });

  it('keeps the right answer on a collapsed card with no reveal copy', async () => {
    const bare = {
      ...fixture,
      cards: fixture.cards.map((card) =>
        card.id === 'quiz-weekday' ? { ...card, body: [], weekdays: undefined } : card,
      ),
    };
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => Promise.resolve(ok(bare)));
    renderMerged();
    await screen.findByText('Australia Merged');

    await userEvent.click(screen.getByRole('button', { name: 'Monday' }));

    // Nothing underneath would name it, so the winning pill stays put.
    expect(screen.getByRole('button', { name: 'Monday' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Friday' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Wednesday' })).not.toBeInTheDocument();
  });

  it('marks an answer that is not an outcome in its own colour', async () => {
    renderMerged();
    await screen.findByText('Australia Merged');

    await userEvent.click(screen.getByRole('button', { name: 'Friday' }));
    await userEvent.click(screen.getByRole('button', { name: 'Ampol' }));

    // A day of the week has no cleared/refused reading, so it does not wear
    // the green that means "cleared" everywhere else in the deck.
    expect(screen.getByRole('button', { name: 'Friday' }).className).toContain('bg-blue-900');
    expect(screen.getByRole('button', { name: 'Ampol' }).className).toContain('bg-approved');
  });

  it('scores any of several right answers on a dead heat', async () => {
    const tied = {
      ...fixture,
      cards: fixture.cards.map((card) =>
        card.id === 'quiz-two'
          ? {
              ...card,
              answers: ['coles', 'avc'],
              body: ['**A dead heat: Coles Group and Australian Venue Co, 22 matters each.**'],
            }
          : card,
      ),
    };
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => Promise.resolve(ok(tied)));
    renderMerged();
    await screen.findByText('Australia Merged');

    // Not the one `answer` names: the other leader scores just the same.
    await userEvent.click(screen.getByRole('button', { name: 'Australian Venue Co' }));
    expect(screen.getByText('Correct')).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'Score: 1 of 3' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Australian Venue Co' }).className)
      .toContain('bg-approved');
  });

  // --- anonymous usage counts -------------------------------------------

  const pinged = () =>
    globalThis.fetch.mock.calls
      .filter(([url]) => String(url).endsWith('/event'))
      .map(([, init]) => JSON.parse(init.body).type);

  it('counts the deck opening, once', async () => {
    renderMerged();
    await screen.findByText('Australia Merged');
    await waitFor(() => expect(pinged()).toContain('merged_open'));
    expect(pinged().filter((t) => t === 'merged_open')).toHaveLength(1);
  });

  it('counts each pick by question and option, and the score once the quiz is done', async () => {
    renderMerged();
    await screen.findByText('Australia Merged');

    await userEvent.click(screen.getByRole('button', { name: 'Friday' }));
    await userEvent.click(screen.getByRole('button', { name: 'Coles' }));
    expect(pinged()).toEqual(expect.arrayContaining([
      'merged_answer_quiz-weekday_Friday',
      'merged_answer_quiz-one_MN-2',
    ]));
    // Two of three answered: no score yet.
    expect(pinged().some((t) => t.startsWith('merged_score_'))).toBe(false);

    await userEvent.click(screen.getByRole('button', { name: 'Coles Group' }));
    expect(pinged()).toContain('merged_answer_quiz-two_coles');
    expect(pinged().filter((t) => t.startsWith('merged_score_'))).toEqual(['merged_score_2_of_3']);
  });

  it('counts nothing for answers restored from an earlier visit', async () => {
    localStorage.setItem(
      'merged_quiz_answers',
      JSON.stringify({ 'quiz-weekday': 'Friday', 'quiz-one': 'MN-1', 'quiz-two': 'coles' }),
    );
    renderMerged();
    await screen.findByText('Australia Merged');
    await waitFor(() => expect(pinged()).toContain('merged_open'));
    expect(pinged().some((t) => t.startsWith('merged_answer_') || t.startsWith('merged_score_')))
      .toBe(false);
  });

  // --- the idle arrow ----------------------------------------------------

  const idleHint = (index) =>
    document.querySelectorAll('[data-card]')[index].querySelector('[data-idle-hint]')
      ?.dataset.idleHint;

  it('brings the arrow back under a card the reader has stayed on', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
      renderMerged();
      await screen.findByText('Australia Merged');
      await user.click(screen.getByRole('button', { name: 'Next card' }));

      // Not straight away: there is a card to read first.
      expect(idleHint(1)).toBe('hidden');
      await act(async () => vi.advanceTimersByTime(8000));
      expect(idleHint(1)).toBe('shown');

      // Moving on starts the wait again, and the card left behind lets go.
      await user.click(screen.getByRole('button', { name: 'Next card' }));
      expect(idleHint(1)).toBe('hidden');
    } finally {
      vi.useRealTimers();
    }
  });

  it('waits for an answer before nudging past a question', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
      renderMerged();
      await screen.findByText('Australia Merged');
      await user.click(screen.getByRole('button', { name: 'Next card' }));
      await user.click(screen.getByRole('button', { name: 'Next card' }));
      // Card 3 is the weekday question.
      await act(async () => vi.advanceTimersByTime(20000));
      expect(idleHint(2)).toBe('hidden');

      // Answering starts the clock: the reveal is something to read.
      await user.click(screen.getByRole('button', { name: 'Friday' }));
      expect(idleHint(2)).toBe('hidden');
      await act(async () => vi.advanceTimersByTime(8000));
      expect(idleHint(2)).toBe('shown');
    } finally {
      vi.useRealTimers();
    }
  });

  it('takes one answer per question and no more', async () => {
    renderMerged();
    await screen.findByText('Australia Merged');

    await userEvent.click(screen.getByRole('button', { name: 'Coles' }));
    // Answering collapses the card to the pick, and that pill is disabled,
    // so there is nothing left to press and no way to improve the score.
    const pick = screen.getByRole('button', { name: 'Coles' });
    expect(pick).toBeDisabled();
    expect(screen.queryByRole('button', { name: 'Ampol' })).not.toBeInTheDocument();
    await userEvent.click(pick);
    expect(screen.getByRole('img', { name: 'Score: 0 of 3' })).toBeInTheDocument();
  });

  it('moves the closing line as the score moves', async () => {
    renderMerged();
    await screen.findByText('Australia Merged');

    await userEvent.click(screen.getByRole('button', { name: 'Ampol' }));
    await userEvent.click(screen.getByRole('button', { name: 'Blackstone' }));
    expect(screen.getByText('One of three.')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Friday' }));
    expect(screen.getByText('Two of three.')).toBeInTheDocument();
  });

  it('builds the share line from the score and the data, not from a template', async () => {
    renderMerged();
    await screen.findByText('Australia Merged');

    await userEvent.click(screen.getByRole('button', { name: 'Friday' }));
    await userEvent.click(screen.getByRole('button', { name: 'Ampol' }));
    await userEvent.click(screen.getByRole('button', { name: 'Coles Group' }));

    // Nothing is printed on the card; the text only exists on the clipboard,
    // and the press that opens the menu is what puts it there.
    const writeText = vi.fn(() => Promise.resolve());
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
    await userEvent.click(screen.getByRole('button', { name: /Share your result/ }));
    expect(writeText).toHaveBeenCalledWith(
      '896 mergers. 1 refused.\nI got 3 out of 3 on Australia Merged 2026\nhttps://mergers.fyi/merged',
    );
  });

  it('ends on one button, not a copy button beside a share button', async () => {
    renderMerged();
    await screen.findByText('Australia Merged');

    await userEvent.click(screen.getByRole('button', { name: /Share your result/ }));
    // The press has already copied, so the item reads as done; either way it
    // is still there, and the menu's point is the other ways to send it.
    const menu = screen.getByRole('dialog', { name: /Share/ });
    expect(
      within(menu).getByRole('button', { name: /Copy your result|Copied/ }),
    ).toBeInTheDocument();
    expect(within(menu).getByRole('link', { name: /LinkedIn/ })).toBeInTheDocument();
    expect(within(menu).getByRole('link', { name: /Bluesky/ })).toBeInTheDocument();
  });

  it('reads the score line from the start, answered or not', async () => {
    renderMerged();
    await screen.findByText('Australia Merged');
    // A question skipped is a question not got right, so there is nothing to
    // wait for: the line reads over an untouched deck as over a finished one.
    expect(screen.getByText(/None of them\./)).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Friday' }));
    expect(screen.getByText(/One of three\./)).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Ampol' }));
    await userEvent.click(screen.getByRole('button', { name: 'Coles Group' }));
    expect(screen.getByText(/All three\./)).toBeInTheDocument();
  });

  it('remembers the answers for a reader who comes back', async () => {
    const first = renderMerged();
    await screen.findByText('Australia Merged');
    await userEvent.click(screen.getByRole('button', { name: 'Friday' }));
    expect(screen.getByRole('img', { name: 'Score: 1 of 3' })).toBeInTheDocument();

    first.unmount();
    renderMerged();
    await screen.findByText('Australia Merged');
    expect(screen.getByRole('img', { name: 'Score: 1 of 3' })).toBeInTheDocument();
    // And the question it answered stays answered.
    expect(screen.getByRole('button', { name: 'Friday' })).toBeDisabled();
  });

  it('forgets an answer to a question the deck no longer asks', async () => {
    // A stored answer naming a card or an option this deck has moved on from
    // would score a question the reader never saw.
    localStorage.setItem(
      'merged_quiz_answers',
      JSON.stringify({ 'quiz-weekday': 'Friday', 'quiz-gone': 'whatever', 'quiz-one': 'MN-404' }),
    );
    renderMerged();
    await screen.findByText('Australia Merged');
    expect(screen.getByRole('img', { name: 'Score: 1 of 3' })).toBeInTheDocument();
    // The one whose option is gone is askable again.
    expect(screen.getByRole('button', { name: 'Ampol' })).toBeEnabled();
  });

  it('plays the same where this browser will not remember anything', async () => {
    const getItem = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    const setItem = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    renderMerged();
    await screen.findByText('Australia Merged');
    await userEvent.click(screen.getByRole('button', { name: 'Friday' }));
    expect(screen.getByRole('img', { name: 'Score: 1 of 3' })).toBeInTheDocument();
    getItem.mockRestore();
    setItem.mockRestore();
  });

  it('starts the deck over without its answers', async () => {
    renderMerged();
    await screen.findByText('Australia Merged');
    await userEvent.click(screen.getByRole('button', { name: 'Friday' }));
    expect(screen.getByRole('img', { name: 'Score: 1 of 3' })).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /Start again/ }));
    expect(screen.getByRole('img', { name: 'Score: 0 of 3' })).toBeInTheDocument();
    // The question is askable again.
    expect(screen.getByRole('button', { name: 'Friday' })).toBeEnabled();
    // And it does not come back on the next visit either.
    expect(localStorage.getItem('merged_quiz_answers')).toBeNull();
  });

  // --- the reader's own card ------------------------------------------------

  it('has something to say to a reader who followed nothing', async () => {
    renderMerged();
    expect(await screen.findByText("You didn't follow any matters this year.")).toBeInTheDocument();
    // The line links out, so it renders as markdown rather than as its source.
    expect(screen.getByText(/There's always next year/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /^learn how here/ })).toHaveAttribute('href', '/faq');
  });

  it('counts the follows this browser already holds', async () => {
    localStorage.setItem('merger_tracker_tracked', JSON.stringify(['MN-1', 'MN-2', 'MN-3']));
    localStorage.setItem(
      'merger_tracker_tracked_industries',
      JSON.stringify([{ code: '4520', name: 'Veterinary Services' }]),
    );
    renderMerged();
    expect(await screen.findByText('You followed 3 matters this year.')).toBeInTheDocument();
    expect(screen.getByText(/Veterinary Services/)).toBeInTheDocument();
  });

  it('counts one follow in the singular', async () => {
    localStorage.setItem('merger_tracker_tracked', JSON.stringify(['MN-1']));
    localStorage.setItem(
      'merger_tracker_tracked_industries',
      JSON.stringify([{ code: '4520', name: 'Veterinary Services' }]),
    );
    renderMerged();
    expect(await screen.findByText('You followed 1 matter this year.')).toBeInTheDocument();
    // The industries line already read the singular; the matters line now does.
    expect(screen.getByText('You followed 1 industry: Veterinary Services.')).toBeInTheDocument();
  });

  // --- before it is published -----------------------------------------------

  const teaser = {
    live: false,
    year: 2026,
    as_at: '2026-11-30',
    coming_soon: {
      id: 'coming-soon',
      kind: 'opening',
      tone: 'primary',
      eyebrow: 'Year in review',
      heading: 'Australia Merged',
      lede: "Australia's first year of mandatory merger control, in review",
      body: ['Coming soon'],
    },
    cards: [],
  };

  it('shows the teaser, not the deck, until the deck is published', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => Promise.resolve(ok(teaser)));
    renderMerged();

    expect(await screen.findByText('Australia Merged')).toBeInTheDocument();
    expect(screen.getByText('Coming soon')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Back to the dashboard/ })).toHaveAttribute(
      'href',
      '/',
    );
  });

  it('gives nothing of the deck away while it waits', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => Promise.resolve(ok(teaser)));
    renderMerged();
    await screen.findByText('Australia Merged');

    // No quiz, no score, and nowhere to go: the deck is not just hidden, it
    // was never sent (LIVE in outputs/merged.py).
    expect(screen.queryByRole('img', { name: /^Score:/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Share your result/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Next card' })).not.toBeInTheDocument();
    expect(screen.queryByRole('tablist')).not.toBeInTheDocument();
  });

  it('draws the teaser with the deck\'s own card, not a second one', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => Promise.resolve(ok(teaser)));
    renderMerged();
    await screen.findByText('Australia Merged');

    // Same component as every card of the deck, so the two cannot drift.
    expect(document.querySelector('[data-card]')).toBeInTheDocument();
  });

  // --- failure --------------------------------------------------------------

  it('says so rather than rendering an empty deck when the data will not load', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => Promise.reject(new Error('offline')));
    renderMerged();
    expect(await screen.findByText(/offline/i)).toBeInTheDocument();
  });

  it('ignores arrow keys fired inside text inputs or dialogs', async () => {
    render(
      <HelmetProvider>
        <MemoryRouter>
          <TrackingProvider>
            <input aria-label="Search box" />
            <div role="dialog">
              <div tabIndex={0} data-testid="dialog-item">Result</div>
            </div>
            <Merged />
          </TrackingProvider>
        </MemoryRouter>
      </HelmetProvider>,
    );
    await screen.findByText('Australia Merged');
    Element.prototype.scrollIntoView.mockClear();

    const input = screen.getByLabelText('Search box');
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }));
    expect(Element.prototype.scrollIntoView).not.toHaveBeenCalled();

    const dialogItem = screen.getByTestId('dialog-item');
    dialogItem.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }));
    expect(Element.prototype.scrollIntoView).not.toHaveBeenCalled();
  });

  it('moves on arrow keys, but not behind a modal or on a browser shortcut', async () => {
    renderMerged();
    await screen.findByText('Australia Merged');
    Element.prototype.scrollIntoView.mockClear();
    const press = (init) => {
      const event = new KeyboardEvent('keydown', { bubbles: true, cancelable: true, ...init });
      act(() => { document.body.dispatchEvent(event); });
      return event;
    };

    // Alt+Left is the browser's Back.
    expect(press({ key: 'ArrowLeft', altKey: true }).defaultPrevented).toBe(false);

    // The palette is open, but a press on its text left focus on the body.
    const modal = document.createElement('div');
    modal.setAttribute('aria-modal', 'true');
    document.body.append(modal);
    press({ key: 'ArrowDown' });
    modal.remove();
    expect(Element.prototype.scrollIntoView).not.toHaveBeenCalled();

    expect(press({ key: 'ArrowDown' }).defaultPrevented).toBe(true);
    expect(Element.prototype.scrollIntoView).toHaveBeenCalledTimes(1);
  });

  it('still updates the URL on scroll when opened with an out-of-range card number', async () => {
    let observerCallback;
    window.IntersectionObserver = class {
      constructor(cb) { observerCallback = cb; }
      observe() {}
      disconnect() {}
    };
    const replaceSpy = vi.spyOn(window.history, 'replaceState').mockImplementation(() => {});
    window.history.pushState({}, '', '/merged/99');

    render(
      <HelmetProvider>
        <MemoryRouter initialEntries={['/merged/99']}>
          <TrackingProvider>
            <Routes>
              <Route path="/merged/:card" element={<Merged />} />
            </Routes>
          </TrackingProvider>
        </MemoryRouter>
      </HelmetProvider>,
    );
    await screen.findByText('Australia Merged');
    replaceSpy.mockClear();

    const cards = document.querySelectorAll('[data-card]');
    act(() => {
      observerCallback([{ target: cards[1], isIntersecting: true, intersectionRatio: 0.9 }]);
    });

    expect(replaceSpy).toHaveBeenCalledWith({}, '', '/merged/2');
    window.history.pushState({}, '', '/');
  });
});
