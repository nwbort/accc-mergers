import { NotificationsFilledIcon, NotificationsIcon } from '../icons';

function BellIcon({ filled = false, className = "w-4 h-4" }) {
  const Icon = filled ? NotificationsFilledIcon : NotificationsIcon;
  return <Icon className={className} aria-hidden="true" />;
}

export default BellIcon;
