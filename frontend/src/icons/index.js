/**
 * Every icon on the site: Google's Material Symbols, Rounded, weight 400 — the
 * Material 3 icon set, whose rounded terminals match the Expressive shapes —
 * plus the brand marks (LinkedIn, Bluesky, GitHub) it doesn't have.
 *
 * Each icon is a module of its own, and this file only re-exports them, because
 * Rollup puts a whole module in one chunk: with every icon defined here, the
 * navbar's few pulled the icons of every page into the initial bundle. The
 * calls in those modules are marked pure for the same reason: a module with
 * side effects is loaded wherever this file is imported. Don't define an icon
 * in this file (__tests__/icons.test.js).
 *
 * A symbol's SVG is read from svg/ at build time: Vite's `?raw` import inlines
 * the file's text. svg/ holds copies of the few files used from the
 * @material-symbols/svg-400 devDependency, whose 23,000 files the deploy build
 * then needn't install. Add an icon by copying a file in symbols/, pointing it
 * at the SVG's name in the package's rounded/ directory (the `-fill` file for
 * the filled style), exporting it here, and running `npm run icons`, which
 * copies the SVG in.
 *
 * Filled or outlined follows M3: icons that sit on a tonal tile or shape (the
 * event tiles, section icons, stat-card icons) and icons that mark a selected
 * or "on" state are filled; icons inside buttons and menus are outlined.
 * Where a symbol has no visible difference between the two, the plain file
 * is used.
 */
export { default as AccountBalanceIcon } from './symbols/AccountBalanceIcon';
export { default as AddIcon } from './symbols/AddIcon';
export { default as AddCircleIcon } from './symbols/AddCircleIcon';
export { default as AndroidIcon } from './symbols/AndroidIcon';
export { default as ApprovalIcon } from './symbols/ApprovalIcon';
export { default as ArrowBackIcon } from './symbols/ArrowBackIcon';
export { default as ArrowDownwardIcon } from './symbols/ArrowDownwardIcon';
export { default as ArrowForwardIcon } from './symbols/ArrowForwardIcon';
export { default as ArrowOutwardIcon } from './symbols/ArrowOutwardIcon';
export { default as ArrowRightAltIcon } from './symbols/ArrowRightAltIcon';
export { default as ArrowUpwardIcon } from './symbols/ArrowUpwardIcon';
export { default as BalanceIcon } from './symbols/BalanceIcon';
export { default as BlockIcon } from './symbols/BlockIcon';
export { default as CalendarMonthIcon } from './symbols/CalendarMonthIcon';
export { default as ChatBubbleIcon } from './symbols/ChatBubbleIcon';
export { default as CheckIcon } from './symbols/CheckIcon';
export { default as CheckCircleIcon } from './symbols/CheckCircleIcon';
export { default as ChevronLeftIcon } from './symbols/ChevronLeftIcon';
export { default as ChevronRightIcon } from './symbols/ChevronRightIcon';
export { default as CloseIcon } from './symbols/CloseIcon';
export { default as ContractEditIcon } from './symbols/ContractEditIcon';
export { default as DescriptionIcon } from './symbols/DescriptionIcon';
export { default as DraftIcon } from './symbols/DraftIcon';
export { default as ErrorIcon } from './symbols/ErrorIcon';
export { default as ForumIcon } from './symbols/ForumIcon';
export { default as GavelIcon } from './symbols/GavelIcon';
export { default as LiveTvIcon } from './symbols/LiveTvIcon';
export { default as GroupIcon } from './symbols/GroupIcon';
export { default as HandshakeIcon } from './symbols/HandshakeIcon';
export { default as HelpIcon } from './symbols/HelpIcon';
export { default as HomeIcon } from './symbols/HomeIcon';
export { default as HomeFilledIcon } from './symbols/HomeFilledIcon';
export { default as HourglassIcon } from './symbols/HourglassIcon';
export { default as InfoIcon } from './symbols/InfoIcon';
export { default as KeyboardArrowDownIcon } from './symbols/KeyboardArrowDownIcon';
export { default as LinkIcon } from './symbols/LinkIcon';
export { default as ListIcon } from './symbols/ListIcon';
export { default as MailIcon } from './symbols/MailIcon';
export { default as ManageSearchIcon } from './symbols/ManageSearchIcon';
export { default as MoreHorizIcon } from './symbols/MoreHorizIcon';
export { default as NewspaperIcon } from './symbols/NewspaperIcon';
export { default as NewspaperFilledIcon } from './symbols/NewspaperFilledIcon';
export { default as NotificationsIcon } from './symbols/NotificationsIcon';
export { default as NotificationsFilledIcon } from './symbols/NotificationsFilledIcon';
export { default as OpenInNewIcon } from './symbols/OpenInNewIcon';
export { default as PauseIcon } from './symbols/PauseIcon';
export { default as ProgressActivityIcon } from './symbols/ProgressActivityIcon';
export { default as QuizIcon } from './symbols/QuizIcon';
export { default as RedoIcon } from './symbols/RedoIcon';
export { default as ScheduleIcon } from './symbols/ScheduleIcon';
export { default as SearchIcon } from './symbols/SearchIcon';
export { default as ShareIcon } from './symbols/ShareIcon';
export { default as ShowChartIcon } from './symbols/ShowChartIcon';
export { default as StacksIcon } from './symbols/StacksIcon';
export { default as StarIcon } from './symbols/StarIcon';
export { default as StarShineIcon } from './symbols/StarShineIcon';
export { default as SwapHorizIcon } from './symbols/SwapHorizIcon';
export { default as TableIcon } from './symbols/TableIcon';
export { default as TimerIcon } from './symbols/TimerIcon';
export { default as TuneIcon } from './symbols/TuneIcon';
export { default as ViewAgendaIcon } from './symbols/ViewAgendaIcon';
export { default as VolunteerActivismIcon } from './symbols/VolunteerActivismIcon';
export { default as WarningIcon } from './symbols/WarningIcon';

export { default as BlueskyIcon } from './brands/BlueskyIcon';
export { default as GitHubIcon } from './brands/GitHubIcon';
export { default as LinkedInIcon } from './brands/LinkedInIcon';
