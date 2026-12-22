import { act, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import LazyOverlay from '../LazyOverlay';
import { lazyChunk } from '../../utils/lazyChunk';

it('fetches its panel on first open, then keeps it mounted when closed', async () => {
  const Panel = ({ isOpen, label }) => <p>{label} {isOpen ? 'open' : 'closed'}</p>;
  const load = vi.fn(async () => ({ default: Panel }));
  const overlay = lazyChunk(load);
  const ui = (isOpen) => <LazyOverlay overlay={overlay} isOpen={isOpen} label="Panel" />;

  const { rerender, container } = render(ui(false));
  expect(load).not.toHaveBeenCalled();
  expect(container).toBeEmptyDOMElement();

  await act(async () => rerender(ui(true)));
  expect(screen.getByText('Panel open')).toBeInTheDocument();

  rerender(ui(false));
  expect(screen.getByText('Panel closed')).toBeInTheDocument();
  expect(load).toHaveBeenCalledTimes(1);
});

it('opens in the same render when its chunk is already in', async () => {
  const overlay = lazyChunk(async () => ({ default: () => <p>Panel</p> }));
  await overlay.load();
  render(<LazyOverlay overlay={overlay} isOpen />);
  expect(screen.getByText('Panel')).toBeInTheDocument();
});
