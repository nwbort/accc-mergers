// The visual half of M3's switch: an outlined track whose handle grows when
// on and springs across. Decorative; the caller's <button role="switch"
// aria-checked> carries the semantics and the label.
function SwitchTrack({ checked, className = '' }) {
  return (
    <span
      aria-hidden="true"
      className={`relative inline-flex h-7 w-12 flex-shrink-0 items-center rounded-full border-2 transition-colors ${
        checked ? 'bg-primary border-primary' : 'bg-surface-container-highest border-outline'
      } ${className}`}
    >
      <span
        className={`inline-block rounded-full transform transition-all duration-300 ease-spring ${
          checked ? 'h-5 w-5 translate-x-[1.375rem] bg-white' : 'h-3.5 w-3.5 translate-x-1.5 bg-outline'
        }`}
      />
    </span>
  );
}

export default SwitchTrack;
