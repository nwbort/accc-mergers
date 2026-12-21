import { afterEach, expect, it } from 'vitest';
import { render } from '@testing-library/react';
import MergerTimeline from '../MergerTimeline';

const merger = {
  merger_id: 'MN-1',
  status: 'Assessment completed',
  effective_notification_datetime: '2026-01-12T12:00:00Z',
  determination_publication_date: '2026-02-10T12:00:00Z',
  end_of_determination_period: '2026-02-24T12:00:00Z',
  accc_determination: 'Approved',
};
const runningOut = (container) => container.querySelectorAll('[class*="animate-clock"]').length;

afterEach(() => { document.documentElement.className = ''; });

it('runs the bar and marker out as the timeline appears', () => {
  const { container } = render(<MergerTimeline merger={merger} />);
  expect(container.querySelector('.clock-fill')).toHaveClass('animate-clock-fill');
  expect(container.querySelector('.clock-marker')).toHaveClass('animate-clock-run');
});

it('leaves the movement to an in-place swap, and does not start once it ends', () => {
  document.documentElement.classList.add('merger-swap-in-place');
  const { container, rerender } = render(<MergerTimeline merger={merger} />);
  document.documentElement.classList.remove('merger-swap-in-place');
  rerender(<MergerTimeline merger={{ ...merger }} />);
  expect(container.querySelector('.clock-marker')).toBeInTheDocument();
  expect(runningOut(container)).toBe(0);
});
