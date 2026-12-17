import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';
import AppealBadge from '../AppealBadge';
import NewBadge from '../NewBadge';
import RefiledBadge from '../RefiledBadge';
import MateriallyIncompleteBadge from '../MateriallyIncompleteBadge';
import StatusBadge from '../StatusBadge';
import WaiverBadge from '../WaiverBadge';
import Navbar from '../Navbar';
import { TrackingProvider } from '../../context/TrackingContext';

/**
 * Guards for accessibility properties that are easy to undo by accident,
 * because nothing about the rendered page looks different when they break.
 */
describe('accessibility invariants', () => {
  // Navbar measures itself to pick a layout; jsdom has no ResizeObserver, and
  // every probe measures 0 wide there, so it settles on the full-width nav.
  beforeAll(() => {
    globalThis.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    };
  });

  // These badges appear once per row in the merger tables. role="status" makes
  // each one a live region, so re-rendering a filtered list would announce
  // every badge on it.
  const badges = [
    ['AppealBadge', <AppealBadge key="a" />],
    ['NewBadge', <NewBadge key="n" />],
    ['RefiledBadge', <RefiledBadge key="r" />],
    ['MateriallyIncompleteBadge', <MateriallyIncompleteBadge key="mi" />],
    ['WaiverBadge', <WaiverBadge key="w" />],
    ['StatusBadge', <StatusBadge key="s" status="Under assessment" />],
  ];

  it.each(badges)('%s is not a live region', (_name, element) => {
    const { container } = render(element);
    expect(container.querySelector('[role="status"]')).toBeNull();
    expect(container.querySelector('[aria-live]')).toBeNull();
    // ...but still carries an accessible name.
    expect(screen.getByRole('img')).toHaveAccessibleName(/\S/);
  });

  it('marks the active navbar link with aria-current', () => {
    render(
      <MemoryRouter initialEntries={['/mergers']}>
        <TrackingProvider>
          <Navbar onOpenSearch={() => {}} />
        </TrackingProvider>
      </MemoryRouter>
    );
    const active = screen.getAllByRole('link', { name: 'Mergers' });
    expect(active.some((link) => link.getAttribute('aria-current') === 'page')).toBe(true);
    const dashboard = screen.getAllByRole('link', { name: 'Dashboard' });
    expect(dashboard.every((link) => !link.hasAttribute('aria-current'))).toBe(true);
  });

  it('gives the navbar landmark a name, since the mobile menu adds a second nav', () => {
    render(
      <MemoryRouter initialEntries={['/']}>
        <TrackingProvider>
          <Navbar onOpenSearch={() => {}} />
        </TrackingProvider>
      </MemoryRouter>
    );
    expect(screen.getByRole('navigation', { name: 'Main' })).toBeInTheDocument();
  });

  describe('phone bottom bar "More" sheet', () => {
    // No width query matches, so the navbar takes its phone layout.
    beforeAll(() => {
      vi.stubGlobal('matchMedia', (query) => ({
        matches: false,
        media: query,
        addEventListener() {},
        removeEventListener() {},
      }));
    });
    afterAll(() => {
      vi.unstubAllGlobals();
    });

    const renderPhoneNavbar = (path = '/') =>
      render(
        <MemoryRouter initialEntries={[path]}>
          <TrackingProvider>
            <Navbar onOpenSearch={() => {}} />
          </TrackingProvider>
          <a href="#after">After the navbar</a>
        </MemoryRouter>
      );

    it('follows its More button in the reading order', async () => {
      const user = userEvent.setup();
      renderPhoneNavbar();
      const more = screen.getByRole('button', { name: 'More' });
      await user.click(more);
      const sheet = document.getElementById('mobile-menu');
      expect(sheet).not.toBeNull();
      expect(more.compareDocumentPosition(sheet) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      // Tab from the button lands on the sheet's first link.
      await user.tab();
      expect(sheet.contains(document.activeElement)).toBe(true);
    });

    it('closes when one of its links is pressed, even the current page', async () => {
      const user = userEvent.setup();
      renderPhoneNavbar('/stats');
      const more = screen.getByRole('button', { name: 'More' });
      await user.click(more);
      const sheet = document.getElementById('mobile-menu');
      const current = [...sheet.querySelectorAll('a')].find((a) => a.getAttribute('aria-current') === 'page');
      expect(current).toBeDefined();
      await user.click(current);
      expect(document.getElementById('mobile-menu')).toBeNull();
      expect(more).toHaveAttribute('aria-expanded', 'false');
    });

    it('closes when focus tabs out of it', async () => {
      const user = userEvent.setup();
      renderPhoneNavbar();
      await user.click(screen.getByRole('button', { name: 'More' }));
      const links = document.getElementById('mobile-menu').querySelectorAll('a');
      links[links.length - 1].focus();
      await user.tab();
      expect(document.activeElement).toHaveTextContent('After the navbar');
      expect(document.getElementById('mobile-menu')).toBeNull();
    });
  });
});
