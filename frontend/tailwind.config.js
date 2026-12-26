/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#F4F6FA",
        surface: "#FFFFFF",
        ink: {
          DEFAULT: "#1D2433",
          muted: "#626D80",
          subtle: "#929BAD",
        },
        line: {
          DEFAULT: "#E4E8F0",
          strong: "#D2D9E5",
        },
        forest: {
          50: "#EEF2FF",
          100: "#E0E7FF",
          200: "#C7D2FE",
          300: "#A5B4FC",
          400: "#818CF8",
          500: "#6366F1",
          600: "#4F46E5",
          700: "#4338CA",
          800: "#3730A3",
          900: "#312E81",
        },
        brand: {
          50: "#FFF7ED",
          100: "#FFEDD5",
          200: "#FED7AA",
          300: "#FDBA74",
          400: "#FB923C",
          500: "#F97316",
          600: "#EA580C",
          700: "#C2410C",
        },
      },
      fontFamily: {
        sans: ["'Plus Jakarta Sans'", "Inter", "system-ui", "-apple-system", "Segoe UI", "Roboto", "sans-serif"],
      },
      boxShadow: {
        soft: "0 1px 2px rgba(29, 36, 51, 0.035), 0 6px 20px -10px rgba(29, 36, 51, 0.07)",
        elevated: "0 2px 6px rgba(29, 36, 51, 0.06), 0 16px 36px -14px rgba(79, 70, 229, 0.12)",
      },
    },
  },
  plugins: [],
};
