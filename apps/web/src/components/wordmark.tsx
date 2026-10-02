// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
export function Wordmark({ className }: { className?: string }) {
  return (
    <span className={className}>
      <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden className="mr-2 inline-block align-[-3px]">
        <circle cx="10" cy="10" r="8.5" fill="none" stroke="currentColor" strokeWidth="1.5" />
        <path d="M1.5 10h17M10 1.5c2.6 2.4 3.9 5.2 3.9 8.5S12.6 16.1 10 18.5C7.4 16.1 6.1 13.3 6.1 10S7.4 3.9 10 1.5Z" fill="none" stroke="currentColor" strokeWidth="1.2" />
      </svg>
      <span className="font-semibold tracking-[0.14em]">ATLAS</span>
    </span>
  );
}
