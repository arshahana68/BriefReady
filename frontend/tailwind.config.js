/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        navy: "#10172A",
        midnight: "#172554",
        violetBrand: "#7C3AED",
        blueBrand: "#3B82F6",
        surfaceLight: "#F8FAFC",
      },
      fontFamily: {
        sans: ['"Plus Jakarta Sans"', "Inter", "system-ui", "sans-serif"],
        mono: ['"JetBrains Mono"', "ui-monospace", "SFMono-Regular", "monospace"],
      },
      boxShadow: {
        glass: "0 12px 40px -12px rgba(16, 23, 42, 0.14)",
        glow: "0 0 40px -8px rgba(124, 58, 237, 0.35)",
      },
      keyframes: {
        floatSlow: {
          "0%, 100%": { transform: "translateY(0px)" },
          "50%": { transform: "translateY(-6px)" },
        },
        pulseSoft: {
          "0%, 100%": { opacity: "0.7" },
          "50%": { opacity: "1" },
        },
        fadeInUp: {
          "0%": { opacity: "0", transform: "translateY(12px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
      },
      animation: {
        floatSlow: "floatSlow 5s ease-in-out infinite",
        pulseSoft: "pulseSoft 3s ease-in-out infinite",
        fadeInUp: "fadeInUp 0.4s ease-out forwards",
      },
    },
  },
  plugins: [],
};
