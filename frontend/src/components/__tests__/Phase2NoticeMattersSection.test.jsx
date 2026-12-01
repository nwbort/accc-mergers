import { describe, it, expect } from 'vitest';
import { render, screen, fireEvent, within } from '@testing-library/react';
import Phase2NoticeMattersSection from '../Phase2NoticeMattersSection';

const merger = {
  status: 'Under assessment',
  events: [
    {
      title: 'Tabcorp - BetMakers - Phase 2 notice',
      phase2_notice_matters_to_investigate: [
        {
          heading: 'Relevant areas of competition',
          items: [
            {
              text: 'The extent to which racing and sports wagering are substitutes, including:',
              sub_items: [
                'whether consumers consider sports and racing wagering close substitutes, and',
                'whether wagering providers with a sports focus competitively constrain providers of racing wagering.',
              ],
            },
            'The extent to which suppliers overlap.',
          ],
        },
      ],
    },
  ],
};

describe('Phase2NoticeMattersSection', () => {
  it('nests sub-bullets under their bullet', () => {
    render(<Phase2NoticeMattersSection merger={merger} />);
    fireEvent.click(screen.getByRole('button'));

    const parent = screen.getByText(/racing and sports wagering are substitutes, including:/).closest('li');
    const nested = within(parent).getByRole('list');
    const subItems = within(nested).getAllByRole('listitem');
    expect(subItems).toHaveLength(2);
    expect(subItems[0]).toHaveTextContent('whether consumers consider sports and racing wagering close substitutes, and');
    expect(parent.textContent).not.toMatch(/\bo whether/);

    expect(screen.getByText('The extent to which suppliers overlap.').tagName).toBe('LI');
  });
});
