import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import MergerTimeline from '../MergerTimeline';

describe('MergerTimeline', () => {
  beforeEach(() => {
    // Pin "now" so the today marker / progress fill is deterministic.
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-06-01T00:00:00Z'));
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('renders notification start and deadline while under assessment', () => {
    render(
      <MergerTimeline
        merger={{
          effective_notification_datetime: '2026-05-18T12:00:00Z',
          end_of_determination_period: '2026-07-01T12:00:00Z',
          status: 'Under assessment',
        }}
      />
    );

    expect(screen.getByText('Notified')).toBeInTheDocument();
    expect(screen.getByText('Deadline')).toBeInTheDocument();
    expect(screen.getByText('18 May 2026')).toBeInTheDocument();
    expect(screen.getByText('01 Jul 2026')).toBeInTheDocument();
    expect(screen.getByText('Today')).toBeInTheDocument();
    expect(screen.getByText(/days left/)).toBeInTheDocument();
  });

  it('ends on the deadline once complete, with the determination as a marker', () => {
    render(
      <MergerTimeline
        merger={{
          effective_notification_datetime: '2026-05-18T12:00:00Z',
          end_of_determination_period: '2026-07-01T12:00:00Z',
          determination_publication_date: '2026-06-10T12:00:00Z',
          accc_determination: 'Approved',
          status: 'Assessment completed',
        }}
      />
    );

    // Right-hand endpoint is the statutory deadline, not the actual date.
    expect(screen.getByText('Deadline')).toBeInTheDocument();
    expect(screen.getByText('01 Jul 2026')).toBeInTheDocument();
    // The actual determination is shown as a labelled marker on the axis.
    expect(screen.getByText('Determination')).toBeInTheDocument();
    expect(screen.getByText('10 Jun 2026')).toBeInTheDocument();
    // No live "today" marker once the assessment is finished.
    expect(screen.queryByText('Today')).not.toBeInTheDocument();
  });

  it('marks the Phase 1 determination date with a hover-only dot when referred to Phase 2', () => {
    render(
      <MergerTimeline
        merger={{
          effective_notification_datetime: '2025-10-10T12:00:00Z',
          end_of_determination_period: '2026-06-05T12:00:00Z',
          stage: 'Phase 2 - detailed assessment',
          phase_1_determination: 'Referred to phase 2',
          phase_1_determination_date: '2026-01-20T12:00:00Z',
          phase_2_determination: 'Approved',
          phase_2_determination_date: '2026-06-02T12:00:00Z',
          determination_publication_date: '2026-06-02T12:00:00Z',
          accc_determination: 'Approved',
          status: 'Assessment completed',
        }}
      />
    );

    // The Phase 1 date is not shown as visible text...
    expect(screen.queryByText('20 Jan 2026')).not.toBeInTheDocument();
    // ...but is exposed via the marker's hover/accessible label.
    expect(
      screen.getByLabelText('Referred to Phase 2 on 20 Jan 2026')
    ).toBeInTheDocument();
  });

  it('marks the Phase 2 determination of a matter now in the public benefit phase', () => {
    vi.setSystemTime(new Date('2026-10-20T00:00:00Z'));
    render(
      <MergerTimeline
        merger={{
          effective_notification_datetime: '2026-03-03T12:00:00Z',
          end_of_determination_period: '2026-12-14T12:00:00Z',
          stage: 'Public benefit phase',
          status: 'Under assessment',
          accc_determination: null,
          public_benefit_in_progress: true,
          phase_1_determination: 'Referred to phase 2',
          phase_1_determination_date: '2026-04-16T12:00:00Z',
          phase_2_determination: 'Not approved',
          phase_2_determination_date: '2026-09-22T12:00:00Z',
        }}
      />
    );

    // Still running: the axis ends on the public benefit deadline.
    expect(screen.getByText('Today')).toBeInTheDocument();
    expect(screen.getByText('14 Dec 2026')).toBeInTheDocument();
    expect(
      screen.getByLabelText('Phase 2 determination: Not approved, made on 22 Sep 2026')
    ).toBeInTheDocument();
  });

  it('marks the public benefit application, assessment and response deadline', () => {
    vi.setSystemTime(new Date('2026-11-12T00:00:00Z'));
    render(
      <MergerTimeline
        merger={{
          effective_notification_datetime: '2026-03-03T12:00:00Z',
          end_of_determination_period: '2027-02-01T12:00:00Z',
          stage: 'Public benefit phase',
          status: 'Under assessment',
          public_benefit_in_progress: true,
          phase_2_determination: 'Not approved',
          phase_2_determination_date: '2026-09-23T12:00:00Z',
          public_benefit_application_date: '2026-10-13T12:00:00Z',
          public_benefit_response_date: '2026-12-01T12:00:00Z',
          events: [
            { date: '2026-11-10T12:00:00Z', title: 'Summary of Public Benefit Assessment', phase: 'Public benefit' },
          ],
        }}
      />
    );

    expect(
      screen.getByLabelText('Applied for public benefit determination, 13 Oct 2026')
    ).toBeInTheDocument();
    expect(
      screen.getByLabelText('Public benefit assessment published, 10 Nov 2026')
    ).toBeInTheDocument();
    const response = screen.getByLabelText('Public benefit responses due, 01 Dec 2026');
    fireEvent.click(response);
    expect(screen.getByText(/have until 01 Dec 2026, business day 35/)).toBeInTheDocument();
  });

  it('projects the public benefit assessment until it is published', () => {
    vi.setSystemTime(new Date('2026-10-20T00:00:00Z'));
    render(
      <MergerTimeline
        merger={{
          effective_notification_datetime: '2026-03-03T12:00:00Z',
          end_of_determination_period: '2027-02-01T12:00:00Z',
          status: 'Under assessment',
          public_benefit_in_progress: true,
          public_benefit_application_date: '2026-10-13T12:00:00Z',
          public_benefit_assessment_date: '2026-11-10T12:00:00Z',
          events: [],
        }}
      />
    );

    expect(
      screen.getByLabelText('Public benefit assessment due, 10 Nov 2026')
    ).toBeInTheDocument();
  });

  it('adds no public benefit markers to a matter that never reached the phase', () => {
    render(
      <MergerTimeline
        merger={{
          effective_notification_datetime: '2026-05-18T12:00:00Z',
          end_of_determination_period: '2026-07-01T12:00:00Z',
          status: 'Under assessment',
        }}
      />
    );

    expect(screen.queryByLabelText(/public benefit/i)).not.toBeInTheDocument();
  });

  it('does not add a Phase 1 marker for a single-phase merger', () => {
    render(
      <MergerTimeline
        merger={{
          effective_notification_datetime: '2026-05-18T12:00:00Z',
          end_of_determination_period: '2026-07-01T12:00:00Z',
          determination_publication_date: '2026-06-10T12:00:00Z',
          accc_determination: 'Approved',
          status: 'Assessment completed',
        }}
      />
    );

    expect(screen.queryByLabelText(/Referred to Phase 2/)).not.toBeInTheDocument();
  });

  it('derives a 25-business-day deadline for a decided waiver', () => {
    render(
      <MergerTimeline
        merger={{
          is_waiver: true,
          effective_notification_datetime: '2026-01-08T12:00:00Z',
          end_of_determination_period: null,
          determination_publication_date: '2026-01-20T12:00:00Z',
          accc_determination: 'Approved',
          status: 'Assessment completed',
        }}
      />
    );

    expect(screen.getByText('Waiver application')).toBeInTheDocument();
    expect(screen.getByText('Deadline')).toBeInTheDocument();
    // 25 business days after 08/01/2026 (allowing for the 23 Dec - 10 Jan
    // non-business period, weekends and ACT public holidays) is 16/02/2026.
    expect(screen.getByText('16 Feb 2026')).toBeInTheDocument();
    expect(screen.getByText('Determination')).toBeInTheDocument();
    expect(screen.getByText('20 Jan 2026')).toBeInTheDocument();
  });

  it('derives a 25-business-day deadline for a pending waiver', () => {
    render(
      <MergerTimeline
        merger={{
          is_waiver: true,
          effective_notification_datetime: '2026-05-18T12:00:00Z',
          end_of_determination_period: null,
          status: 'Under assessment',
        }}
      />
    );

    expect(screen.getByText('Waiver application')).toBeInTheDocument();
    expect(screen.getByText('Deadline')).toBeInTheDocument();
    expect(screen.getByText('Today')).toBeInTheDocument();
  });

  it('shows "Due today" rather than "Overdue" on the deadline\'s own calendar day', () => {
    // "Now" is pinned to 2026-06-01T00:00:00Z in beforeEach, which is after
    // local midnight on the deadline day everywhere behind UTC (including
    // Australia/Sydney) — so a naive instant comparison would already read
    // as overdue even though the deadline day hasn't finished yet.
    render(
      <MergerTimeline
        merger={{
          effective_notification_datetime: '2026-04-01T12:00:00Z',
          end_of_determination_period: '2026-06-01T12:00:00Z',
          status: 'Under assessment',
        }}
      />
    );

    expect(screen.getByText('Due today')).toBeInTheDocument();
    expect(screen.queryByText('Overdue')).not.toBeInTheDocument();
  });

  it('shows "Overdue" once the deadline day has fully passed', () => {
    render(
      <MergerTimeline
        merger={{
          effective_notification_datetime: '2026-04-01T12:00:00Z',
          end_of_determination_period: '2026-05-20T12:00:00Z',
          status: 'Under assessment',
        }}
      />
    );

    expect(screen.getByText('Overdue')).toBeInTheDocument();
    expect(screen.queryByText('Due today')).not.toBeInTheDocument();
  });

  it('falls back to a labelled view when no proportional axis is available', () => {
    render(
      <MergerTimeline
        merger={{
          effective_notification_datetime: null,
          original_notification_datetime: '2026-04-01T12:00:00Z',
          status: 'Assessment suspended',
        }}
      />
    );

    expect(screen.getByText(/None . assessment suspended/i)).toBeInTheDocument();
    expect(screen.getByText(/originally 01 Apr 2026/i)).toBeInTheDocument();
  });

  it('shows a materially incomplete notification as pending, not against its stale deadline', () => {
    render(
      <MergerTimeline
        merger={{
          effective_notification_datetime: null,
          original_notification_datetime: '2026-05-18T12:00:00Z',
          end_of_determination_period: '2026-07-01T12:00:00Z',
          status: 'Under assessment',
          materially_incomplete: true,
        }}
      />
    );

    expect(screen.getByText('Pending – materially incomplete')).toBeInTheDocument();
    expect(screen.getByText(/lodged 18 May 2026/i)).toBeInTheDocument();
    expect(screen.queryByText('Deadline')).not.toBeInTheDocument();
  });

  describe('expected determination band', () => {
    // Notified 18 May 2026, 30-BD statutory deadline 1 Jul 2026, "today" is
    // 1 Jun 2026. 15 business days from 18 May lands on 10 Jun 2026 (1 and 8
    // June are ACT public holidays) — still ahead of today, so the forecast
    // is live.
    const running = {
      effective_notification_datetime: '2026-05-18T12:00:00Z',
      end_of_determination_period: '2026-07-01T12:00:00Z',
      status: 'Under assessment',
    };

    it('shades the expected determination window while it is still ahead', () => {
      render(
        <MergerTimeline
          merger={{
            ...running,
            phase_1_estimate: {
              expected_business_days: 15,
              range_business_days: [15, 17],
              basis: 'industry',
              sample_size: 9,
            },
          }}
        />
      );

      const band = screen.getByLabelText(/Expected determination/);
      expect(band).toHaveAttribute('title', expect.stringContaining('10 Jun 2026'));
      expect(band.getAttribute('title')).toBe(
        'Expected determination \u00b7 10 Jun 2026 \u00b7 15-17 business days'
      );
      // Shaded across a range, not pinned to a single point.
      expect(parseFloat(band.style.width)).toBeGreaterThan(0);
      expect(screen.getByText('Expected determination')).toBeInTheDocument();
    });

    it('holds the left edge at today so the band is never in the past', () => {
      render(
        <MergerTimeline
          merger={{
            ...running,
            // 5-20 BDs: the bottom of the range is already behind "today".
            phase_1_estimate: {
              expected_business_days: 18,
              range_business_days: [5, 20],
              basis: 'global',
              sample_size: 178,
            },
          }}
        />
      );

      const band = screen.getByLabelText(/Expected determination/);
      // Today (1 Jun) sits 14/44 calendar days along 18 May -> 1 Jul.
      expect(parseFloat(band.style.left)).toBeCloseTo((14 / 44) * 100, 1);
    });

    it('starts the held band after the gap beyond the today handle, at any hour', () => {
      // 9am and 11pm on 1 June in Sydney.
      for (const now of ['2026-05-31T23:00:00Z', '2026-06-01T13:00:00Z']) {
        vi.setSystemTime(new Date(now));
        const { unmount } = render(
          <MergerTimeline
            merger={{
              ...running,
              phase_1_estimate: { expected_business_days: 18, range_business_days: [5, 20] },
            }}
          />
        );
        const band = screen.getByLabelText(/Expected determination/);
        expect(band.style.left).toBe(screen.getByLabelText('Today').style.left);
        expect(band.style.clipPath).toContain('6px');
        unmount();
      }
    });

    it('still shows a sliver of the band on the last day of its window', () => {
      // 10 business days from 18 May is 2 June: all the width is behind today.
      vi.setSystemTime(new Date('2026-06-02T00:00:00Z'));
      render(
        <MergerTimeline
          merger={{
            ...running,
            phase_1_estimate: { expected_business_days: 8, range_business_days: [5, 10] },
          }}
        />
      );
      const band = screen.getByLabelText(/Expected determination/);
      expect(parseFloat(band.style.width)).toBe(0);
      // More than the 6px its clip path takes off the front.
      expect(parseFloat(band.style.minWidth)).toBe(10);
    });

    it('marks today at the very start on the day of notification', () => {
      vi.setSystemTime(new Date('2026-05-18T00:00:00Z'));
      render(<MergerTimeline merger={running} />);
      expect(screen.getByLabelText('Today').style.left).toBe('0%');
    });

    it('falls back to the point estimate when the range has no width', () => {
      render(
        <MergerTimeline
          merger={{
            ...running,
            phase_1_estimate: {
              expected_business_days: 15,
              range_business_days: [15, 15],
              basis: 'global',
              sample_size: 178,
            },
          }}
        />
      );

      const band = screen.getByLabelText(/Expected determination/);
      expect(band.getAttribute('title')).toBe(
        'Expected determination \u00b7 10 Jun 2026 \u00b7 15 business days'
      );
    });

    it('collapses to a "soon" pip once the forecast window has closed', () => {
      render(
        <MergerTimeline
          merger={{
            ...running,
            // 4-5 BDs from 18 May is 22-25 May — the whole window is behind
            // "today" (1 Jun), but the matter is still inside its clock.
            phase_1_estimate: {
              expected_business_days: 5,
              range_business_days: [4, 5],
              basis: 'global',
              sample_size: 178,
            },
          }}
        />
      );

      const pip = screen.getByLabelText('Determination expected soon');
      // Fixed-size, since the window it described no longer maps to the axis.
      expect(pip.style.width).toBe('24px');
      expect(screen.getByText('Expected determination soon')).toBeInTheDocument();
      expect(screen.queryByText('Expected determination')).not.toBeInTheDocument();
    });

    it('keeps the band while the window is open even though its median passed', () => {
      render(
        <MergerTimeline
          merger={{
            ...running,
            // Median 10 BDs (1 Jun) is today, but the window runs to 20 BDs.
            phase_1_estimate: {
              expected_business_days: 10,
              range_business_days: [8, 20],
              basis: 'global',
              sample_size: 178,
            },
          }}
        />
      );

      const band = screen.getByLabelText(/Expected determination/);
      expect(parseFloat(band.style.width)).toBeGreaterThan(0);
      expect(screen.queryByText('Expected determination soon')).not.toBeInTheDocument();
    });

    it('shows no forecast at all once the statutory deadline has passed', () => {
      render(
        <MergerTimeline
          merger={{
            effective_notification_datetime: '2026-04-01T12:00:00Z',
            end_of_determination_period: '2026-05-20T12:00:00Z',
            status: 'Under assessment',
            phase_1_estimate: { expected_business_days: 10, basis: 'global', sample_size: 178 },
          }}
        />
      );

      // Overdue: there's no today marker on the axis to anchor a pip to.
      expect(screen.getByText('Overdue')).toBeInTheDocument();
      expect(screen.queryByLabelText(/Expected determination/)).not.toBeInTheDocument();
      expect(screen.queryByText(/Expected determination/)).not.toBeInTheDocument();
    });

    it('drops the band once phase 1 has actually concluded', () => {
      render(
        <MergerTimeline
          merger={{
            ...running,
            phase_1_determination: 'Approved',
            phase_1_determination_date: '2026-05-29T12:00:00Z',
            determination_publication_date: '2026-05-29T12:00:00Z',
            phase_1_estimate: { expected_business_days: 15, basis: 'global', sample_size: 178 },
          }}
        />
      );

      expect(screen.queryByLabelText(/Expected determination/)).not.toBeInTheDocument();
    });

    it('drops the band when the estimate runs past the statutory deadline', () => {
      render(
        <MergerTimeline
          merger={{
            ...running,
            phase_1_estimate: { expected_business_days: 40, basis: 'global', sample_size: 178 },
          }}
        />
      );

      expect(screen.queryByLabelText(/Expected determination/)).not.toBeInTheDocument();
    });

    it('renders nothing extra when the merger carries no estimate', () => {
      render(<MergerTimeline merger={running} />);

      expect(screen.queryByLabelText(/Expected determination/)).not.toBeInTheDocument();
      expect(screen.queryByText('Expected determination')).not.toBeInTheDocument();
    });

    it('drops its label rather than colliding with the "Today" label', () => {
      // A narrow track: the two fixed-width label boxes cannot both fit, so the
      // forecast label gives way to the actual state of the matter.
      vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({
        width: 200, height: 96, top: 0, left: 0, right: 200, bottom: 96, x: 0, y: 0,
        toJSON: () => ({}),
      });

      render(
        <MergerTimeline
          merger={{
            ...running,
            phase_1_estimate: {
              expected_business_days: 15,
              range_business_days: [15, 17],
              basis: 'global',
              sample_size: 178,
            },
          }}
        />
      );

      // The band itself stays — only its label stands down.
      expect(screen.getByLabelText(/Expected determination/)).toBeInTheDocument();
      expect(screen.queryByText('Expected determination')).not.toBeInTheDocument();
      expect(screen.getByText('Today')).toBeInTheDocument();
    });

    it('drops the "soon" label when the track has no room beside "Today"', () => {
      vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({
        width: 200, height: 96, top: 0, left: 0, right: 200, bottom: 96, x: 0, y: 0,
        toJSON: () => ({}),
      });

      render(
        <MergerTimeline
          merger={{
            ...running,
            phase_1_estimate: {
              expected_business_days: 5,
              range_business_days: [4, 5],
              basis: 'global',
              sample_size: 178,
            },
          }}
        />
      );

      // The pip stays; only its label gives way to "Today".
      expect(screen.getByLabelText('Determination expected soon')).toBeInTheDocument();
      expect(screen.queryByText('Expected determination soon')).not.toBeInTheDocument();
      expect(screen.getByText('Today')).toBeInTheDocument();
    });

    it('keeps its label when the track is wide enough to clear "Today"', () => {
      vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({
        width: 1400, height: 96, top: 0, left: 0, right: 1400, bottom: 96, x: 0, y: 0,
        toJSON: () => ({}),
      });

      render(
        <MergerTimeline
          merger={{
            ...running,
            phase_1_estimate: {
              expected_business_days: 25,
              range_business_days: [24, 26],
              basis: 'global',
              sample_size: 178,
            },
          }}
        />
      );

      expect(screen.getByText('Expected determination')).toBeInTheDocument();
      expect(screen.getByText('Today')).toBeInTheDocument();
    });

    // Touch devices never show a title tooltip, so every marker that carries
    // one is also a button that opens the same detail — spelled out — in a
    // panel under the timeline.
    describe('tap-to-open explanation', () => {
      const withEstimate = {
        ...running,
        phase_1_estimate: {
          expected_business_days: 15,
          range_business_days: [15, 17],
          basis: 'industry',
          anzsic_level: 'division',
          sample_size: 53,
        },
      };

      it('opens the explanation when the band is tapped', () => {
        render(<MergerTimeline merger={withEstimate} />);

        const band = screen.getByLabelText(/Expected determination/);
        expect(band).toHaveAttribute('aria-expanded', 'false');
        expect(screen.queryByText(/Around 10 Jun 2026,/)).not.toBeInTheDocument();

        fireEvent.click(band);

        expect(band).toHaveAttribute('aria-expanded', 'true');
        expect(
          screen.getByText('Around 10 Jun 2026, 15-17 business days after notification.')
        ).toBeInTheDocument();
      });

      it('explains the "soon" pip, including that its window has passed', () => {
        render(
          <MergerTimeline
            merger={{
              ...running,
              phase_1_estimate: {
                expected_business_days: 5,
                range_business_days: [4, 5],
                basis: 'global',
                sample_size: 178,
              },
            }}
          />
        );

        fireEvent.click(screen.getByLabelText('Determination expected soon'));

        expect(screen.getByText(/Was expected around 25 May 2026/)).toBeInTheDocument();
      });

      it('closes on a second tap, on Escape, and on a tap outside', () => {
        render(<MergerTimeline merger={withEstimate} />);
        const band = screen.getByLabelText(/Expected determination/);

        fireEvent.click(band);
        fireEvent.click(band);
        expect(screen.queryByText(/Around 10 Jun 2026,/)).not.toBeInTheDocument();

        fireEvent.click(band);
        fireEvent.keyDown(document, { key: 'Escape' });
        expect(screen.queryByText(/Around 10 Jun 2026,/)).not.toBeInTheDocument();

        fireEvent.click(band);
        fireEvent.pointerDown(document.body);
        expect(screen.queryByText(/Around 10 Jun 2026,/)).not.toBeInTheDocument();
      });

      it('closes with the dedicated close button', () => {
        render(<MergerTimeline merger={withEstimate} />);

        fireEvent.click(screen.getByLabelText(/Expected determination/));
        fireEvent.click(screen.getByLabelText('Close explanation'));

        expect(screen.queryByText(/Around 10 Jun 2026,/)).not.toBeInTheDocument();
      });

      it('opens the Phase 2 referral date from its dot', () => {
        render(
          <MergerTimeline
            merger={{
              effective_notification_datetime: '2025-10-10T12:00:00Z',
              end_of_determination_period: '2026-06-05T12:00:00Z',
              phase_1_determination: 'Referred to phase 2',
              phase_1_determination_date: '2026-01-20T12:00:00Z',
              status: 'Under assessment',
            }}
          />
        );

        fireEvent.click(screen.getByLabelText('Referred to Phase 2 on 20 Jan 2026'));

        expect(screen.getByText('Phase 1 ended on 20 Jan 2026.')).toBeInTheDocument();
      });
    });
  });
  describe('tribunal review', () => {
    const matter = {
      effective_notification_datetime: '2025-11-27T12:00:00Z',
      end_of_determination_period: '2026-07-02T12:00:00Z',
      determination_publication_date: '2026-07-01T12:00:00Z',
      accc_determination: 'Not approved',
      status: 'Assessment completed',
    };
    const live = {
      appellant: 'Coles',
      status: 'current',
      outcome: null,
      filed_date: '2026-07-15',
      hearing_date: '2026-11-09',
      hearing_end_date: '2026-11-19',
      decision_due_date: '2027-01-11',
      extension_days: 60,
    };
    const decided = {
      ...live,
      status: 'concluded',
      outcome: 'set_aside',
      effective_determination: 'Approved',
      concluded_date: '2026-12-22',
    };

    it('keeps the deadline and marks an early decision where it happened', () => {
      vi.setSystemTime(new Date('2027-01-15T00:00:00Z'));
      render(<MergerTimeline merger={{ ...matter, appeal: decided }} />);

      expect(screen.getByText('ACCC determination')).toBeInTheDocument();
      expect(screen.getByText('01 Jul 2026')).toBeInTheDocument();
      expect(screen.getByText('Tribunal decision')).toBeInTheDocument();
      expect(screen.getByText('22 Dec 2026')).toBeInTheDocument();
      expect(screen.getByText('Tribunal deadline')).toBeInTheDocument();
      expect(screen.getByText('11 Jan 2027')).toBeInTheDocument();
      expect(screen.queryByText('Deadline')).not.toBeInTheDocument();
      expect(screen.getByRole('img', { name: 'ACCC determination: Not approved' })).toHaveClass('bg-refused');
      expect(screen.getByRole('button', { name: 'Tribunal decision: Approved, 22 Dec 2026' })).toHaveClass('bg-approved');

      fireEvent.click(screen.getByRole('button', { name: /^Tribunal review/ }));
      expect(screen.getByText('Filed 15 Jul 2026 by Coles; decided 22 Dec 2026: Approved. The Tribunal had until 11 Jan 2027 to decide.')).toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Tribunal hearing started 09 Nov 2026' })).toBeInTheDocument();
    });

    it('ends on a decision handed down on the last day', () => {
      vi.setSystemTime(new Date('2027-01-15T00:00:00Z'));
      render(<MergerTimeline merger={{ ...matter, appeal: { ...decided, concluded_date: '2027-01-11' } }} />);

      expect(screen.getByText('Tribunal decision')).toBeInTheDocument();
      expect(screen.queryByText('Tribunal deadline')).not.toBeInTheDocument();
      expect(screen.getByRole('img', { name: 'Tribunal decision: Approved' })).toHaveClass('bg-approved');
    });

    it('ends a live review on the day its decision is due', () => {
      vi.setSystemTime(new Date('2026-09-01T00:00:00Z'));
      render(<MergerTimeline merger={{ ...matter, appeal: live }} />);

      expect(screen.getByText('Tribunal decision due')).toBeInTheDocument();
      expect(screen.getByText('11 Jan 2027')).toBeInTheDocument();
      expect(screen.getByText('Today')).toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Tribunal hearing starts 09 Nov 2026' })).toBeInTheDocument();

      fireEvent.click(screen.getByRole('button', { name: /^Tribunal review/ }));
      expect(screen.getByText(
        'Filed 15 Jul 2026 by Coles; hearing 09 Nov 2026 to 19 Nov 2026. The Tribunal has until 11 Jan 2027 to decide, including a 60-day extension.'
      )).toBeInTheDocument();
    });

    it('reads as pending once the deadline we know of has passed', () => {
      vi.setSystemTime(new Date('2027-01-20T00:00:00Z'));
      render(<MergerTimeline merger={{ ...matter, appeal: live }} />);

      expect(screen.getByText('Tribunal decision')).toBeInTheDocument();
      expect(screen.getByText('Pending')).toBeInTheDocument();
    });

    it('keeps the deadline and marks a withdrawal where it happened', () => {
      vi.setSystemTime(new Date('2027-01-15T00:00:00Z'));
      render(
        <MergerTimeline
          merger={{
            ...matter,
            appeal: { ...live, status: 'concluded', outcome: 'withdrawn', concluded_date: '2026-10-20' },
          }}
        />
      );

      expect(screen.getByText('Tribunal deadline')).toBeInTheDocument();
      expect(screen.getByText('11 Jan 2027')).toBeInTheDocument();
      expect(screen.getByText('Appeal withdrawn')).toBeInTheDocument();
      expect(screen.getByText('20 Oct 2026')).toBeInTheDocument();
      expect(screen.queryByText('Today')).not.toBeInTheDocument();
      // The hearing it was listed for never happened.
      expect(screen.queryByRole('button', { name: /Tribunal hearing/ })).not.toBeInTheDocument();

      fireEvent.click(screen.getByRole('button', { name: 'Appeal withdrawn 20 Oct 2026' }));
      expect(screen.getByText(
        'Filed 15 Jul 2026 by Coles; withdrawn 20 Oct 2026. The Tribunal had until 11 Jan 2027 to decide.'
      )).toBeInTheDocument();
    });

    it('ends on the withdrawal when no deadline is known', () => {
      vi.setSystemTime(new Date('2027-01-15T00:00:00Z'));
      render(
        <MergerTimeline
          merger={{ ...matter, appeal: { ...decided, outcome: 'withdrawn', effective_determination: null, decision_due_date: null } }}
        />
      );

      expect(screen.getByText('Appeal withdrawn')).toBeInTheDocument();
      expect(screen.getByRole('img', { name: 'Appeal withdrawn' })).toHaveClass('bg-appeal');
    });

    it('leaves the timeline alone during a public benefit application', () => {
      vi.setSystemTime(new Date('2026-12-22T00:00:00Z'));
      render(
        <MergerTimeline
          merger={{
            ...matter,
            status: 'Under assessment',
            accc_determination: null,
            determination_publication_date: null,
            public_benefit_in_progress: true,
            end_of_determination_period: '2027-02-01T12:00:00Z',
            appeal: live,
          }}
        />
      );

      expect(screen.getByText('Deadline')).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: /Tribunal/ })).not.toBeInTheDocument();
    });

    it('leaves out a review filed before the determination the axis marks', () => {
      vi.setSystemTime(new Date('2026-09-01T00:00:00Z'));
      render(<MergerTimeline merger={{ ...matter, appeal: { ...live, filed_date: '2026-06-01' } }} />);

      expect(screen.getByText('Deadline')).toBeInTheDocument();
    });
  });

  describe('timeline extensions', () => {
    const extended = {
      effective_notification_datetime: '2026-05-21T12:00:00Z',
      end_of_determination_period: '2026-07-20T12:00:00Z',
      status: 'Under assessment',
      events: [
        { date: '2026-06-19T12:00:00Z', title: 'Timeline extended by 10 business days - following request by parties' },
      ],
    };

    it('shades the extended stretch at the end of the clock, with the detail on hover', () => {
      render(<MergerTimeline merger={extended} />);

      const band = screen.getByLabelText(
        'Phase 1 timeline extended by 10 business days on 19 Jun 2026, following request by parties'
      );
      expect(band).toHaveAttribute('title', expect.stringContaining('following request by parties'));
      // 10 of the axis's 40 business days, ending on the deadline.
      expect(parseFloat(band.style.left)).toBeGreaterThan(70);
      expect(parseFloat(band.style.left) + parseFloat(band.style.width)).toBeCloseTo(100, 5);
    });

    it('opens the explanation when tapped', () => {
      render(<MergerTimeline merger={extended} />);

      fireEvent.click(screen.getByLabelText(/timeline extended by 10 business days/));

      expect(
        screen.getByText(
          'Granted 19 Jun 2026, following request by parties. Moved the Phase 1 deadline from 06 Jul 2026 to 20 Jul 2026.'
        )
      ).toBeInTheDocument();
    });

    it('drops the at-filing forecast once the timeline has been extended', () => {
      render(
        <MergerTimeline
          merger={{
            ...extended,
            phase_1_estimate: {
              expected_business_days: 5,
              range_business_days: [4, 5],
              basis: 'global',
              sample_size: 178,
            },
          }}
        />
      );

      expect(screen.queryByLabelText('Determination expected soon')).not.toBeInTheDocument();
      expect(screen.queryByLabelText(/Expected determination/)).not.toBeInTheDocument();
    });

    it('draws nothing for a matter without extensions', () => {
      render(<MergerTimeline merger={{ ...extended, events: [] }} />);

      expect(screen.queryByLabelText(/timeline extended/)).not.toBeInTheDocument();
    });
  });
});
