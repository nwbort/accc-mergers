/**
 * Every icon on the site that isn't a brand mark: Google's Material Symbols,
 * Rounded, weight 400 — the Material 3 icon set, whose rounded terminals
 * match the Expressive shapes. Brand marks (LinkedIn, Bluesky, GitHub) aren't
 * in Material Symbols and stay on react-icons.
 *
 * Each SVG is read from @material-symbols/svg-400 at build time: Vite's `?raw`
 * import inlines the file's text, so only the icons named here are bundled and
 * the package itself never ships. Add an icon by importing its file here (the
 * `-fill` file for the filled style) and exporting it through createSymbol.
 *
 * Filled or outlined follows M3: icons that sit on a tonal tile or shape (the
 * event tiles, section icons, stat-card icons) and icons that mark a selected
 * or "on" state are filled; icons inside buttons and menus are outlined.
 * Where a symbol has no visible difference between the two, the plain file
 * is used.
 */
import { createSymbol } from './createSymbol';

import accountBalanceFillSvg from '@material-symbols/svg-400/rounded/account_balance-fill.svg?raw';
import addSvg from '@material-symbols/svg-400/rounded/add.svg?raw';
import addCircleFillSvg from '@material-symbols/svg-400/rounded/add_circle-fill.svg?raw';
import androidSvg from '@material-symbols/svg-400/rounded/android.svg?raw';
import approvalFillSvg from '@material-symbols/svg-400/rounded/approval-fill.svg?raw';
import arrowBackSvg from '@material-symbols/svg-400/rounded/arrow_back.svg?raw';
import arrowDownwardSvg from '@material-symbols/svg-400/rounded/arrow_downward.svg?raw';
import arrowForwardSvg from '@material-symbols/svg-400/rounded/arrow_forward.svg?raw';
import arrowOutwardSvg from '@material-symbols/svg-400/rounded/arrow_outward.svg?raw';
import arrowRightAltSvg from '@material-symbols/svg-400/rounded/arrow_right_alt.svg?raw';
import arrowUpwardSvg from '@material-symbols/svg-400/rounded/arrow_upward.svg?raw';
import balanceSvg from '@material-symbols/svg-400/rounded/balance.svg?raw';
import blockSvg from '@material-symbols/svg-400/rounded/block.svg?raw';
import calendarMonthFillSvg from '@material-symbols/svg-400/rounded/calendar_month-fill.svg?raw';
import chatBubbleFillSvg from '@material-symbols/svg-400/rounded/chat_bubble-fill.svg?raw';
import checkSvg from '@material-symbols/svg-400/rounded/check.svg?raw';
import checkCircleFillSvg from '@material-symbols/svg-400/rounded/check_circle-fill.svg?raw';
import chevronLeftSvg from '@material-symbols/svg-400/rounded/chevron_left.svg?raw';
import chevronRightSvg from '@material-symbols/svg-400/rounded/chevron_right.svg?raw';
import closeSvg from '@material-symbols/svg-400/rounded/close.svg?raw';
import contractEditFillSvg from '@material-symbols/svg-400/rounded/contract_edit-fill.svg?raw';
import descriptionFillSvg from '@material-symbols/svg-400/rounded/description-fill.svg?raw';
import draftFillSvg from '@material-symbols/svg-400/rounded/draft-fill.svg?raw';
import errorFillSvg from '@material-symbols/svg-400/rounded/error-fill.svg?raw';
import forumFillSvg from '@material-symbols/svg-400/rounded/forum-fill.svg?raw';
import gavelSvg from '@material-symbols/svg-400/rounded/gavel.svg?raw';
import liveTvFillSvg from '@material-symbols/svg-400/rounded/live_tv-fill.svg?raw';
import groupFillSvg from '@material-symbols/svg-400/rounded/group-fill.svg?raw';
import handshakeFillSvg from '@material-symbols/svg-400/rounded/handshake-fill.svg?raw';
import helpSvg from '@material-symbols/svg-400/rounded/help.svg?raw';
import homeSvg from '@material-symbols/svg-400/rounded/home.svg?raw';
import homeFillSvg from '@material-symbols/svg-400/rounded/home-fill.svg?raw';
import hourglassTopFillSvg from '@material-symbols/svg-400/rounded/hourglass_top-fill.svg?raw';
import infoFillSvg from '@material-symbols/svg-400/rounded/info-fill.svg?raw';
import keyboardArrowDownSvg from '@material-symbols/svg-400/rounded/keyboard_arrow_down.svg?raw';
import linkSvg from '@material-symbols/svg-400/rounded/link.svg?raw';
import formatListBulletedSvg from '@material-symbols/svg-400/rounded/format_list_bulleted.svg?raw';
import mailSvg from '@material-symbols/svg-400/rounded/mail.svg?raw';
import manageSearchSvg from '@material-symbols/svg-400/rounded/manage_search.svg?raw';
import moreHorizSvg from '@material-symbols/svg-400/rounded/more_horiz.svg?raw';
import newspaperSvg from '@material-symbols/svg-400/rounded/newspaper.svg?raw';
import newspaperFillSvg from '@material-symbols/svg-400/rounded/newspaper-fill.svg?raw';
import notificationsSvg from '@material-symbols/svg-400/rounded/notifications.svg?raw';
import notificationsFillSvg from '@material-symbols/svg-400/rounded/notifications-fill.svg?raw';
import openInNewSvg from '@material-symbols/svg-400/rounded/open_in_new.svg?raw';
import pauseSvg from '@material-symbols/svg-400/rounded/pause.svg?raw';
import progressActivitySvg from '@material-symbols/svg-400/rounded/progress_activity.svg?raw';
import quizFillSvg from '@material-symbols/svg-400/rounded/quiz-fill.svg?raw';
import redoSvg from '@material-symbols/svg-400/rounded/redo.svg?raw';
import scheduleSvg from '@material-symbols/svg-400/rounded/schedule.svg?raw';
import searchSvg from '@material-symbols/svg-400/rounded/search.svg?raw';
import shareSvg from '@material-symbols/svg-400/rounded/share.svg?raw';
import showChartSvg from '@material-symbols/svg-400/rounded/show_chart.svg?raw';
import stacksFillSvg from '@material-symbols/svg-400/rounded/stacks-fill.svg?raw';
import starFillSvg from '@material-symbols/svg-400/rounded/star-fill.svg?raw';
import starShineFillSvg from '@material-symbols/svg-400/rounded/star_shine-fill.svg?raw';
import swapHorizSvg from '@material-symbols/svg-400/rounded/swap_horiz.svg?raw';
import tableSvg from '@material-symbols/svg-400/rounded/table.svg?raw';
import timerFillSvg from '@material-symbols/svg-400/rounded/timer-fill.svg?raw';
import tuneSvg from '@material-symbols/svg-400/rounded/tune.svg?raw';
import viewAgendaSvg from '@material-symbols/svg-400/rounded/view_agenda.svg?raw';
import volunteerActivismFillSvg from '@material-symbols/svg-400/rounded/volunteer_activism-fill.svg?raw';
import warningFillSvg from '@material-symbols/svg-400/rounded/warning-fill.svg?raw';

export const AccountBalanceIcon = createSymbol(accountBalanceFillSvg, 'AccountBalanceIcon');
export const AddIcon = createSymbol(addSvg, 'AddIcon');
export const AddCircleIcon = createSymbol(addCircleFillSvg, 'AddCircleIcon');
export const AndroidIcon = createSymbol(androidSvg, 'AndroidIcon');
export const ApprovalIcon = createSymbol(approvalFillSvg, 'ApprovalIcon');
export const ArrowBackIcon = createSymbol(arrowBackSvg, 'ArrowBackIcon');
export const ArrowDownwardIcon = createSymbol(arrowDownwardSvg, 'ArrowDownwardIcon');
export const ArrowForwardIcon = createSymbol(arrowForwardSvg, 'ArrowForwardIcon');
export const ArrowOutwardIcon = createSymbol(arrowOutwardSvg, 'ArrowOutwardIcon');
export const ArrowRightAltIcon = createSymbol(arrowRightAltSvg, 'ArrowRightAltIcon');
export const ArrowUpwardIcon = createSymbol(arrowUpwardSvg, 'ArrowUpwardIcon');
export const BalanceIcon = createSymbol(balanceSvg, 'BalanceIcon');
export const BlockIcon = createSymbol(blockSvg, 'BlockIcon');
export const CalendarMonthIcon = createSymbol(calendarMonthFillSvg, 'CalendarMonthIcon');
export const ChatBubbleIcon = createSymbol(chatBubbleFillSvg, 'ChatBubbleIcon');
export const CheckIcon = createSymbol(checkSvg, 'CheckIcon');
export const CheckCircleIcon = createSymbol(checkCircleFillSvg, 'CheckCircleIcon');
export const ChevronLeftIcon = createSymbol(chevronLeftSvg, 'ChevronLeftIcon');
export const ChevronRightIcon = createSymbol(chevronRightSvg, 'ChevronRightIcon');
export const CloseIcon = createSymbol(closeSvg, 'CloseIcon');
export const ContractEditIcon = createSymbol(contractEditFillSvg, 'ContractEditIcon');
export const DescriptionIcon = createSymbol(descriptionFillSvg, 'DescriptionIcon');
export const DraftIcon = createSymbol(draftFillSvg, 'DraftIcon');
export const ErrorIcon = createSymbol(errorFillSvg, 'ErrorIcon');
export const ForumIcon = createSymbol(forumFillSvg, 'ForumIcon');
export const GavelIcon = createSymbol(gavelSvg, 'GavelIcon');
export const LiveTvIcon = createSymbol(liveTvFillSvg, 'LiveTvIcon');
export const GroupIcon = createSymbol(groupFillSvg, 'GroupIcon');
export const HandshakeIcon = createSymbol(handshakeFillSvg, 'HandshakeIcon');
export const HelpIcon = createSymbol(helpSvg, 'HelpIcon');
export const HomeIcon = createSymbol(homeSvg, 'HomeIcon');
export const HomeFilledIcon = createSymbol(homeFillSvg, 'HomeFilledIcon');
export const HourglassIcon = createSymbol(hourglassTopFillSvg, 'HourglassIcon');
export const InfoIcon = createSymbol(infoFillSvg, 'InfoIcon');
export const KeyboardArrowDownIcon = createSymbol(keyboardArrowDownSvg, 'KeyboardArrowDownIcon');
export const LinkIcon = createSymbol(linkSvg, 'LinkIcon');
export const ListIcon = createSymbol(formatListBulletedSvg, 'ListIcon');
export const MailIcon = createSymbol(mailSvg, 'MailIcon');
export const ManageSearchIcon = createSymbol(manageSearchSvg, 'ManageSearchIcon');
export const MoreHorizIcon = createSymbol(moreHorizSvg, 'MoreHorizIcon');
export const NewspaperIcon = createSymbol(newspaperSvg, 'NewspaperIcon');
export const NewspaperFilledIcon = createSymbol(newspaperFillSvg, 'NewspaperFilledIcon');
export const NotificationsIcon = createSymbol(notificationsSvg, 'NotificationsIcon');
export const NotificationsFilledIcon = createSymbol(notificationsFillSvg, 'NotificationsFilledIcon');
export const OpenInNewIcon = createSymbol(openInNewSvg, 'OpenInNewIcon');
export const PauseIcon = createSymbol(pauseSvg, 'PauseIcon');
export const ProgressActivityIcon = createSymbol(progressActivitySvg, 'ProgressActivityIcon');
export const QuizIcon = createSymbol(quizFillSvg, 'QuizIcon');
export const RedoIcon = createSymbol(redoSvg, 'RedoIcon');
export const ScheduleIcon = createSymbol(scheduleSvg, 'ScheduleIcon');
export const SearchIcon = createSymbol(searchSvg, 'SearchIcon');
export const ShareIcon = createSymbol(shareSvg, 'ShareIcon');
export const ShowChartIcon = createSymbol(showChartSvg, 'ShowChartIcon');
export const StacksIcon = createSymbol(stacksFillSvg, 'StacksIcon');
export const StarIcon = createSymbol(starFillSvg, 'StarIcon');
export const StarShineIcon = createSymbol(starShineFillSvg, 'StarShineIcon');
export const SwapHorizIcon = createSymbol(swapHorizSvg, 'SwapHorizIcon');
export const TableIcon = createSymbol(tableSvg, 'TableIcon');
export const TimerIcon = createSymbol(timerFillSvg, 'TimerIcon');
export const TuneIcon = createSymbol(tuneSvg, 'TuneIcon');
export const ViewAgendaIcon = createSymbol(viewAgendaSvg, 'ViewAgendaIcon');
export const VolunteerActivismIcon = createSymbol(volunteerActivismFillSvg, 'VolunteerActivismIcon');
export const WarningIcon = createSymbol(warningFillSvg, 'WarningIcon');
