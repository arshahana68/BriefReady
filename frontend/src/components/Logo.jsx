import React from "react";

export default function Logo({ dark = false, compact = false }) {
  return (
    <div className="inline-flex items-center gap-2.5 select-none">
      <div className="relative flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-[#7C3AED] to-[#3B82F6] shadow-md shadow-[#7C3AED]/25">
        <svg
          width="20"
          height="20"
          viewBox="0 0 24 24"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
          aria-hidden="true"
        >
          <path
            d="M6 7.5H18M6 12H14M6 16.5H11"
            stroke="white"
            strokeWidth="2.2"
            strokeLinecap="round"
          />
          <circle cx="17.5" cy="16.5" r="2.5" fill="#10B981" stroke="white" strokeWidth="1.2" />
        </svg>
      </div>
      {!compact && (
        <div className="flex flex-col leading-none">
          <span
            className={`text-lg font-extrabold tracking-tight ${
              dark ? "text-white" : "text-[#10172A]"
            }`}
          >
            Brief<span className="text-[#7C3AED]">Ready</span>
          </span>
          <span
            className={`text-[10px] font-medium tracking-wider uppercase ${
              dark ? "text-slate-400" : "text-slate-500"
            }`}
          >
            Clarity Engine
          </span>
        </div>
      )}
    </div>
  );
}
