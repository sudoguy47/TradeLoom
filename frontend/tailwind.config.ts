import type { Config } from "tailwindcss";

/**
 * TradeLoom — Linear Precision (Unslop) adapted for enterprise trade finance.
 * Single token source of truth lives in globals.css (:root). This config maps
 * the same values into Tailwind utilities — do not invent a competing scale.
 */
const config: Config = {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#08090a",
        surface: { DEFAULT: "#0f1011", elevated: "#161719" },
        elev: "#161719",
        interactive: "#1c1e22",
        ink: "#f7f8f8",
        muted: "#9297a1",
        line: "rgba(255,255,255,0.09)",
        accent: { DEFAULT: "#5e6ad2", hover: "#6d78dd", soft: "rgba(94,106,210,0.16)" },
        ok: "#4cb782",
        warn: "#d7a642",
        danger: "#eb5757",
        info: "#70a5eb",
        brand: {
          50: "#12131f",
          100: "#1a1b2d",
          200: "#2a2c48",
          300: "#3f4270",
          500: "#5e6ad2",
          600: "#5e6ad2",
          700: "#5e6ad2",
          800: "#6d78dd",
          900: "#08090a",
        },
      },
      boxShadow: {
        card: "0 1px 2px rgba(0,0,0,0.24)",
        raised: "0 0 0 1px rgba(255,255,255,0.04), 0 8px 24px rgba(0,0,0,0.28)",
        overlay: "0 0 0 1px rgba(255,255,255,0.06), 0 16px 48px rgba(0,0,0,0.36)",
      },
      borderRadius: {
        sm: "4px",
        md: "6px",
        lg: "8px",
        xl: "12px",
      },
      transitionTimingFunction: {
        unslop: "cubic-bezier(0.25,0.46,0.45,0.94)",
      },
    },
  },
  plugins: [],
};

export default config;
