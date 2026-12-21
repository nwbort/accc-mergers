import { Link, useNavigate } from 'react-router';
import { mergerPath } from '../utils/slug';
import { canAnimateSwap, prefetchMerger, swapToMerger } from '../utils/mergerTransition';

/**
 * A link from one merger's page to another's, fading between the two in place
 * (utils/mergerTransition.js). An ordinary link in every other way: a new tab,
 * a modified click and a browser without view transitions all work as usual.
 */
function MergerSwapLink({ mergerId, mergerName, children, ...props }) {
  const navigate = useNavigate();
  const to = mergerPath(mergerId, mergerName);
  const prefetch = () => prefetchMerger(mergerId);

  const onClick = (event) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    if (!canAnimateSwap()) return;
    event.preventDefault();
    swapToMerger(mergerId, () => navigate(to));
  };

  return (
    <Link {...props} to={to} onClick={onClick} onPointerEnter={prefetch} onFocus={prefetch}>
      {children}
    </Link>
  );
}

export default MergerSwapLink;
