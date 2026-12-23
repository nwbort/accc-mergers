import { act, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import FeedbackPopup from '../FeedbackPopup';

vi.mock('../../utils/trackEvent', () => ({
  FEATURE_EVENTS: {
    FEEDBACK_POPUP_DISMISSED: 'feedback_popup_dismissed',
    FEEDBACK_POPUP_CLICKED: 'feedback_popup_clicked',
    DESIGN_LOVE: 'design_love',
    DESIGN_HATE: 'design_hate',
  },
  pingFeatureEvent: vi.fn(),
}));

describe('FeedbackPopup storage guards', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('does not crash on mount, vote, or dismiss when localStorage throws', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('Blocked', 'SecurityError');
    });
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('Blocked', 'SecurityError');
    });

    render(
      <MemoryRouter>
        <FeedbackPopup enabled />
      </MemoryRouter>
    );

    act(() => {
      vi.advanceTimersByTime(3 * 60_000);
    });
    expect(screen.getByRole('dialog', { name: 'Feedback on the new design' })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Love it' }));
    expect(screen.getByRole('status')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Dismiss' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });
});
