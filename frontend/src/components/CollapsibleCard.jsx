import { useId, useState } from 'react';
import { FaChevronDown } from 'react-icons/fa';
import { CARD, CARD_TITLE } from '../utils/classNames';

function CollapsibleCard({ icon, iconBgClass = 'bg-gray-100', title, subtitle, onExpand, children }) {
  const [isExpanded, setIsExpanded] = useState(false);
  const panelId = useId();

  const handleToggle = () => {
    const next = !isExpanded;
    setIsExpanded(next);
    if (next && onExpand) onExpand();
  };

  return (
    <div className={`${CARD} mb-6 overflow-hidden`}>
      <button
        type="button"
        onClick={handleToggle}
        className="w-full text-left p-6 flex items-center justify-between gap-4 hover:bg-primary/[0.04] transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-primary"
        aria-expanded={isExpanded}
        aria-controls={panelId}
      >
        <div className="flex items-center gap-3 min-w-0">
          <div className={`flex-shrink-0 w-10 h-10 rounded-full flex items-center justify-center ${iconBgClass}`}>
            {icon}
          </div>
          <div className="min-w-0">
            <h2 className={CARD_TITLE}>
              {title}
            </h2>
            {subtitle && (
              <p className="text-xs text-gray-500 mt-0.5">{subtitle}</p>
            )}
          </div>
        </div>
        {/* M3's expand affordance: the chevron in a tonal circle, turning
            on the spring as the card opens. */}
        <span className="flex-shrink-0 w-9 h-9 rounded-full bg-surface-container flex items-center justify-center" aria-hidden="true">
          <FaChevronDown
            className={`w-4 h-4 text-gray-700 transition-transform duration-300 ease-spring ${isExpanded ? 'rotate-180' : ''}`}
          />
        </span>
      </button>

      {isExpanded && (
        <div id={panelId} className="px-6 pb-6 border-t border-surface-container-high">
          {children}
        </div>
      )}
    </div>
  );
}

export default CollapsibleCard;
