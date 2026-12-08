import {
  FaCirclePlus,
  FaCircleExclamation,
  FaCircleCheck,
  FaRegComments,
  FaHourglassHalf,
  FaGavel,
  FaArrowRight,
  FaTriangleExclamation,
  FaHandshake,
  FaFileSignature,
  FaStamp,
  FaFileLines,
  FaHandHoldingHeart,
  FaBan,
  FaScaleBalanced,
  FaLandmark,
  FaCircleInfo,
} from 'react-icons/fa6';
import { EVENT_ACCENTS } from './eventAccents';

// Every event type recent-events.json can carry (the Python classifier,
// scripts/generate/static_data/outputs/recent_events.py, decides which an
// event is). `shown` decides whether the dashboard's "Recent events" timeline
// lists it: the feed publishes every type, so narrowing the timeline is a
// matter of flipping a flag here, not of regenerating the data.
//
// Hidden by default: notifications, phase 1 and waiver determinations (the
// dashboard's own cards already list them) and the routine phase 1
// consultation every notification gets. Second-round consultations — phase 2,
// remedy and public benefit questionnaires — stay.
//
// Key order is significance: within a day the timeline lists the most
// consequential events first (recentEventRank). `plural` is a collapsed
// group's label ("3 timeline extensions"). Each type wears a colour family
// from constants/eventAccents.js (its tile, label, and hover), shared with
// UpcomingEventsTimeline's.
export const RECENT_EVENT_TYPES = {
  tribunal: {
    label: 'Tribunal',
    plural: 'Tribunal filings',
    Icon: FaScaleBalanced,
    ...EVENT_ACCENTS.rose,
    shown: true,
  },
  federal_court: {
    label: 'Federal Court',
    plural: 'Federal Court filings',
    Icon: FaLandmark,
    ...EVENT_ACCENTS.rose,
    shown: true,
  },
  phase_2_determination: {
    label: 'Phase 2 determination',
    plural: 'phase 2 determinations',
    Icon: FaGavel,
    ...EVENT_ACCENTS.purple,
    shown: true,
  },
  reasons: {
    label: 'Reasons',
    plural: 'reasons documents',
    Icon: FaFileLines,
    ...EVENT_ACCENTS.purple,
    shown: true,
  },
  undertaking_accepted: {
    label: 'Undertaking accepted',
    plural: 'undertakings accepted',
    Icon: FaFileSignature,
    ...EVENT_ACCENTS.emerald,
    shown: true,
  },
  ceased: {
    label: 'Ceased',
    plural: 'assessments ceased',
    Icon: FaBan,
    ...EVENT_ACCENTS.gray,
    shown: true,
  },
  phase_2_referral: {
    label: 'Phase 2 referral',
    plural: 'phase 2 referrals',
    Icon: FaArrowRight,
    ...EVENT_ACCENTS.amber,
    shown: true,
  },
  competition_concerns: {
    label: 'Concerns notice',
    plural: 'concerns notices',
    Icon: FaTriangleExclamation,
    ...EVENT_ACCENTS.amber,
    shown: true,
  },
  public_benefit: {
    label: 'Public benefit',
    plural: 'public benefit documents',
    Icon: FaHandHoldingHeart,
    ...EVENT_ACCENTS.teal,
    shown: true,
  },
  remedy_offer: {
    label: 'Remedy offer',
    plural: 'remedy offers',
    Icon: FaHandshake,
    ...EVENT_ACCENTS.emerald,
    shown: true,
  },
  remedy_questionnaire: {
    label: 'Remedy consultation',
    plural: 'remedy consultations',
    Icon: FaRegComments,
    ...EVENT_ACCENTS.emerald,
    shown: true,
  },
  phase_2_consultation: {
    label: 'Phase 2 consultation',
    plural: 'phase 2 consultations',
    Icon: FaRegComments,
    ...EVENT_ACCENTS.blue,
    shown: true,
  },
  materially_incomplete: {
    label: 'Materially incomplete',
    plural: 'notifications held materially incomplete',
    Icon: FaCircleExclamation,
    ...EVENT_ACCENTS.orange,
    shown: true,
  },
  notification_completed: {
    label: 'Notification re-completed',
    plural: 'notifications re-completed',
    Icon: FaCircleCheck,
    ...EVENT_ACCENTS.primary,
    shown: true,
  },
  timeline_extension: {
    label: 'Timeline extended',
    plural: 'timeline extensions',
    Icon: FaHourglassHalf,
    ...EVENT_ACCENTS.sky,
    shown: true,
  },
  other: {
    label: 'Other',
    plural: 'other events',
    Icon: FaCircleInfo,
    ...EVENT_ACCENTS.gray,
    shown: true,
  },
  // Hidden: already on the dashboard's cards, or routine.
  phase_1_determination: {
    label: 'Phase 1 determination',
    plural: 'phase 1 determinations',
    Icon: FaGavel,
    ...EVENT_ACCENTS.purple,
    shown: false,
  },
  waiver_determination: {
    label: 'Waiver determination',
    plural: 'waiver determinations',
    Icon: FaStamp,
    ...EVENT_ACCENTS.gray,
    shown: false,
  },
  notified: {
    label: 'Notified',
    plural: 'notifications',
    Icon: FaCirclePlus,
    ...EVENT_ACCENTS.primary,
    shown: false,
  },
  questionnaire: {
    label: 'Consultation',
    plural: 'consultations',
    Icon: FaRegComments,
    ...EVENT_ACCENTS.blue,
    shown: false,
  },
};

const TYPE_ORDER = Object.keys(RECENT_EVENT_TYPES);

// A type the frontend doesn't know yet (the classifier grew one before this
// file did) reads as "Other" rather than disappearing.
export const getRecentEventType = (type) => RECENT_EVENT_TYPES[type] || RECENT_EVENT_TYPES.other;

export const isRecentEventShown = (event) => getRecentEventType(event.type).shown;

// Position in significance order; unknown types sort with "other".
export const recentEventRank = (type) => {
  const index = TYPE_ORDER.indexOf(type);
  return index === -1 ? TYPE_ORDER.indexOf('other') : index;
};
