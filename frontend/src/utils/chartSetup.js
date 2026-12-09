/**
 * Single Chart.js registration point for the whole site. Import for its side
 * effect from any module that renders a chart:
 *
 *     import '../utils/chartSetup';
 *
 * Chart.js registration is a global, cumulative singleton, but it used to be
 * declared per page — Statistics registered the scales and elements its charts
 * needed, Dashboard registered the arc element its doughnut needed. That works
 * only for as long as every chart lives on the page that registered for it, and
 * it fails in two ways once one doesn't:
 *
 * 1. A shared chart component rendered on a page that never registered its
 *    pieces throws (`"category" is not a registered scale`) and takes the whole
 *    route down through the error boundary. This is what happened when
 *    TurnaroundTrendChart moved to /current-status.
 * 2. Worse, it can appear to work. Because registration is global and routes
 *    are lazy-loaded, a page with an incomplete set still renders if the user
 *    happened to visit a page that registered the missing piece first — so the
 *    bug reproduces only on a cold direct load of that route.
 *
 * Registering the union here removes both. react-chartjs-2's typed components
 * (`Line`, `Bar`, `Doughnut`) register their own *controller*, so only scales,
 * elements and plugins need listing. There is no bundle cost: vite.config.js
 * already emits chart.js as one shared `chart` chunk, so the whole library
 * ships to any page with a chart no matter how little of it is registered.
 *
 * Adding a chart type that needs a piece not listed here (a radial scale, say)
 * means adding it here, not in the page.
 *
 * The same reasoning holds for how the charts look, so the site's chart
 * defaults are set here too, in Material 3 terms, and a chart's own options
 * only say what is particular to it:
 *
 * - Type is the site's: Inter, 12px, with 11px tick labels. Text, ticks and
 *   axis titles are on-surface-variant, the scheme's muted ink.
 * - Grid lines are surface-container, a hairline in the page's own tint; the
 *   axis line is outline-variant, M3's divider.
 * - The tooltip is M3's plain tooltip: inverse surface (the neutral palette's
 *   gray-800, the tone the scheme puts there) with its light ink, 4px
 *   corners, no caret, and round colour keys.
 * - Legends key with the dataset's point style, a circle unless the chart
 *   asks for another.
 * - Bars round their ends at 6px. Doughnut segments are rounded and parted by
 *   a gap, as M3 Expressive draws a segmented indicator, so two neighbouring
 *   outcomes never run together.
 *
 * The doughnut's gap is a *dataset* default (`datasets.doughnut.spacing`),
 * which Chart.js only creates when the controller registers, and a later
 * registration merges the controller's own defaults back over whatever was
 * set. So the controllers are registered here, before the defaults are
 * written; react-chartjs-2's own registration of them is then a no-op.
 */
import {
  Chart as ChartJS,
  ArcElement,
  BarController,
  BarElement,
  CategoryScale,
  DoughnutController,
  Filler,
  Legend,
  LinearScale,
  LineController,
  LineElement,
  PointElement,
  Title,
  Tooltip,
} from 'chart.js';
import m3 from '../theme/m3-theme.json';

ChartJS.register(
  BarController,
  DoughnutController,
  LineController,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  BarElement,
  ArcElement,
  Filler,
  Title,
  Tooltip,
  Legend
);

const ROLE = m3.colors;
const INVERSE_SURFACE = m3.gray[800];
const INVERSE_ON_SURFACE = m3.gray[100];

const { defaults } = ChartJS;

defaults.font.family =
  "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Roboto', sans-serif";
defaults.font.size = 12;
defaults.color = ROLE['on-surface-variant'];

defaults.scale.grid.color = ROLE['surface-container'];
defaults.scale.border.color = ROLE['outline-variant'];
defaults.scale.ticks.font = { size: 11 };

defaults.plugins.legend.labels.usePointStyle = true;
defaults.plugins.legend.labels.pointStyle = 'circle';
defaults.plugins.legend.labels.padding = 16;

Object.assign(defaults.plugins.tooltip, {
  backgroundColor: INVERSE_SURFACE,
  titleColor: INVERSE_ON_SURFACE,
  bodyColor: INVERSE_ON_SURFACE,
  footerColor: INVERSE_ON_SURFACE,
  titleFont: { weight: '600' },
  cornerRadius: 4,
  padding: { x: 10, y: 8 },
  caretSize: 0,
  caretPadding: 8,
  boxPadding: 4,
  usePointStyle: true,
});

defaults.elements.bar.borderRadius = 6;
defaults.elements.arc.borderWidth = 0;
defaults.elements.arc.borderRadius = 6;
defaults.datasets.doughnut.spacing = 3;
