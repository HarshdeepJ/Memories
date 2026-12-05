import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        paper: {
          50: "#FFFFFF",
          100: "#FAF9F6",
          200: "#F2EFE9",
          300: "#E8E4DC",
        },
        ink: {
          900: "#1A1918",
          700: "#3E3B37",
          500: "#6F6A63",
          400: "#9A948C",
        },
        bronze: {
          400: "#C5943B",
          500: "#A87928",
          600: "#8A611C",
        },
      },
      fontFamily: {
        serif: ["var(--font-playfair)", "Georgia", "serif"],
        sans: ["var(--font-inter)", "system-ui", "sans-serif"],
      },
      boxShadow: {
        soft: "0 1px 2px rgba(26, 25, 24, 0.04), 0 8px 24px rgba(26, 25, 24, 0.04)",
        card: "0 2px 6px rgba(26, 25, 24, 0.04), 0 16px 40px rgba(26, 25, 24, 0.06)",
      },
    },
  },
  plugins: [],
};

export default config;
