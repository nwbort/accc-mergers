// A nav label that is as wide in either weight: the active link is semibold
// and the rest medium, so a plain label widened when it became the current
// page and nudged every link after it along. An invisible, zero-height
// semibold copy (a pseudo-element, so it is neither in the DOM text nor in the
// accessible name) holds the wider of the two widths whichever is shown.
function NavLabel({ children }) {
  return (
    <span
      data-label={children}
      className="inline-flex flex-col after:h-0 after:overflow-hidden after:invisible after:select-none after:font-semibold after:content-[attr(data-label)]"
    >
      {children}
    </span>
  );
}

export default NavLabel;
