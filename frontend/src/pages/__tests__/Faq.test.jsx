import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it } from 'vitest';
import { FaqPage } from '../Faq';

describe('FaqPage', () => {
  it('passes the error string to ErrorMessage instead of rendering undefined', () => {
    render(
      <MemoryRouter>
        <FaqPage items={null} loading={false} error="HTTP 503" />
      </MemoryRouter>
    );

    const alert = screen.getByRole('alert');
    expect(alert).toHaveTextContent('HTTP 503');
    expect(alert).not.toHaveTextContent('undefined');
  });
});
