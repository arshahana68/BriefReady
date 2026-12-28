import React, { useId } from "react";

export default function Logo({ dark = false, compact = false }) {
  const uid = useId().replace(/:/g, "");
  const docGradId = `brDocGrad-${uid}`;
  const upperCurlId = `brUpperCurl-${uid}`;
  const lowerCurlId = `brLowerCurl-${uid}`;
  const checkGradId = `brCheckGrad-${uid}`;
  const swooshGradId = `brSwooshGrad-${uid}`;

  return (
    <div className="inline-flex items-center gap-2.5 select-none">
      <div className="relative flex h-10 w-10 shrink-0 items-center justify-center">
        <svg
          width="40"
          height="40"
          viewBox="0 0 64 64"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
          aria-hidden="true"
          className="h-10 w-10 overflow-visible"
        >
          <defs>
            <linearGradient
              id={docGradId}
              x1="12"
              y1="8"
              x2="36"
              y2="48"
              gradientUnits="userSpaceOnUse"
            >
              <stop offset="0%" stopColor="#FFFFFF" />
              <stop offset="52%" stopColor="#EDE9FE" />
              <stop offset="100%" stopColor="#C4B5FD" />
            </linearGradient>
            <linearGradient
              id={upperCurlId}
              x1="34"
              y1="9"
              x2="52"
              y2="33"
              gradientUnits="userSpaceOnUse"
            >
              <stop offset="0%" stopColor="#C084FC" />
              <stop offset="50%" stopColor="#7C3AED" />
              <stop offset="100%" stopColor="#4C1D95" />
            </linearGradient>
            <linearGradient
              id={lowerCurlId}
              x1="16"
              y1="54"
              x2="56"
              y2="34"
              gradientUnits="userSpaceOnUse"
            >
              <stop offset="0%" stopColor="#5B21B6" />
              <stop offset="55%" stopColor="#7C3AED" />
              <stop offset="100%" stopColor="#A855F7" />
            </linearGradient>
            <linearGradient
              id={checkGradId}
              x1="15"
              y1="36"
              x2="43"
              y2="21"
              gradientUnits="userSpaceOnUse"
            >
              <stop offset="0%" stopColor="#DDD6FE" />
              <stop offset="45%" stopColor="#F5F3FF" />
              <stop offset="100%" stopColor="#FFFFFF" />
            </linearGradient>
            <linearGradient
              id={swooshGradId}
              x1="4"
              y1="48"
              x2="59"
              y2="14"
              gradientUnits="userSpaceOnUse"
            >
              <stop offset="0%" stopColor={dark ? "#F3E8FF" : "#C084FC"} />
              <stop offset="48%" stopColor="#9333EA" />
              <stop offset="100%" stopColor={dark ? "#E9D5FF" : "#7C3AED"} />
            </linearGradient>
          </defs>

          {/* Stylized B lower ribbon curl */}
          <path
            d="M14 50.5 L34.5 50.5 C46.5 50.5 54 45.5 54 37.5 C54 31 48 28 39.5 27.5 L36 33.5 C41.5 34.2 44.5 36.2 44.5 39 C44.5 42.5 40.5 44.8 33 44.8 L16.5 44.8 Z"
            fill={`url(#${lowerCurlId})`}
          />

          {/* Stylized B upper curl folding behind document */}
          <path
            d="M27 8.5 L37.5 8.5 C46.5 8.5 51.5 13.5 51.5 20 C51.5 25.8 46.5 29.8 38.5 30.2 L35 23.5 C40.5 23.2 43 21.2 43 18.8 C43 16.2 40.5 14.5 35.5 14.5 L29 14.5 Z"
            fill={`url(#${upperCurlId})`}
          />
          <path
            d="M35.5 14.5 C39.5 14.5 42.2 16.5 42.2 19.5 C42.2 22.8 39.2 25.2 34.5 25.8 L38.5 30.2 C43 29.8 46.8 27 46.8 22.2 C46.8 17 42.5 13.8 36 13.8 Z"
            fill="#3B0764"
            opacity="0.48"
          />

          {/* Main purple-tinted document sheet */}
          <path
            d="M19.5 8.5 L34.5 8.5 C37.2 8.5 39 10.4 38.6 13.2 L34.4 42.2 C34 44.8 31.8 46.5 29.2 46.5 L12.2 46.5 C9.6 46.5 8.2 44.5 8.7 41.8 L14.4 13.2 C14.9 10.4 17 8.5 19.5 8.5 Z"
            fill={`url(#${docGradId})`}
            stroke={dark ? "#A78BFA" : "#6D28D9"}
            strokeWidth="1.35"
          />

          {/* Three horizontal brief lines */}
          <path
            d="M18.8 15.8 H32.2 M17.9 21 H31.2 M17 26.2 H27.2"
            stroke="#1E1B4B"
            strokeWidth="2.6"
            strokeLinecap="round"
          />

          {/* Orbital glowing swoosh arc */}
          <path
            d="M6.5 44 C11 53.5 29 56.5 45.5 49.5 C57.5 44.5 61 30 57.5 18.5"
            stroke={`url(#${swooshGradId})`}
            strokeWidth="2.4"
            strokeLinecap="round"
          />

          {/* Bold checkmark with deep outline and luminous lavender-white fill */}
          <path
            d="M15.2 34.8 L22.2 41.8 L42.5 21.5"
            stroke="#0F0A24"
            strokeWidth="7.8"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <path
            d="M15.2 34.8 L22.2 41.8 L42.5 21.5"
            stroke={`url(#${checkGradId})`}
            strokeWidth="3.7"
            strokeLinecap="round"
            strokeLinejoin="round"
          />

          {/* 4-point AI clarity sparkle */}
          <path
            d="M54 3.5 L56.1 9.4 L62 11.5 L56.1 13.6 L54 19.5 L51.9 13.6 L46 11.5 L51.9 9.4 Z"
            fill="#FFFFFF"
            stroke="#7C3AED"
            strokeWidth="1.25"
            strokeLinejoin="round"
          />
        </svg>
      </div>
      {!compact && (
        <div className="flex flex-col leading-none">
          <span
            className={`text-lg font-extrabold tracking-tight ${
              dark ? "text-white" : "text-[#10172A]"
            }`}
          >
            Brief<span className={dark ? "text-[#A78BFA]" : "text-[#7C3AED]"}>Ready</span>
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
