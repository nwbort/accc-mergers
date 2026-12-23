import { act, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { MemoryRouter } from 'react-router';
import Navbar from '../Navbar';
import { TrackingProvider } from '../../context/TrackingContext';

function scrollTo(y) {
  act(() => {
    window.scrollY = y;
    window.dispatchEvent(new Event('scroll'));
  });
}

describe('Navbar on scroll', () => {
  beforeEach(() => {
    vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} });
    window.matchMedia = window.matchMedia || (() => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  });
  afterEach(() => {
    window.scrollY = 0;
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('hides scrolling down, returns scrolling up, and binds one listener', () => {
    const listen = vi.spyOn(window, 'addEventListener');
    render(
      <TrackingProvider>
        <MemoryRouter>
          <Navbar onOpenSearch={() => {}} />
        </MemoryRouter>
      </TrackingProvider>
    );
    const nav = screen.getByRole('navigation', { name: 'Main' });
    expect(nav).toHaveClass('translate-y-0', 'bg-white');
    scrollTo(20);
    expect(nav).toHaveClass('translate-y-0', 'bg-surface-container');
    scrollTo(400);
    scrollTo(500);
    expect(nav).toHaveClass('-translate-y-full');
    scrollTo(450);
    expect(nav).toHaveClass('translate-y-0');
    scrollTo(0);
    expect(nav).toHaveClass('bg-white');
    expect(listen.mock.calls.filter(([type]) => type === 'scroll')).toHaveLength(1);
  });

  it('shows shortcut hint badges on "g" and hides them automatically after 2 seconds', () => {
    vi.useFakeTimers();
    vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener() {}, removeEventListener() {} }));
    const { container } = render(
      <TrackingProvider>
        <MemoryRouter>
          <Navbar onOpenSearch={() => {}} />
        </MemoryRouter>
      </TrackingProvider>
    );

    expect(container.querySelector('.animate-pop-in')).toBeNull();

    act(() => {
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'g' }));
    });
    expect(container.querySelector('.animate-pop-in')).not.toBeNull();

    act(() => {
      vi.advanceTimersByTime(2000);
    });
    expect(container.querySelector('.animate-pop-in')).toBeNull();
  });
});
