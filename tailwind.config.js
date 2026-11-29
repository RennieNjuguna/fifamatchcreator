/** @type {import('tailwindcss').Config} */
module.exports = {
  darkMode: "class",
  content: [
    "./generator/templates/**/*.html",
    "./static/js/**/*.js",
  ],
  theme: {
    extend: {
      colors: {
        primary: "#011231",
        secondary: "#edb607",
      },
      fontFamily: {
        sans: ['"Plus Jakarta Sans"', '"Inter"', "ui-sans-serif", "system-ui", "sans-serif"],
        ea: ['"Saira Condensed"', '"Teko"', '"Barlow Condensed"', "ui-sans-serif", "sans-serif"],
        mono: ['"JetBrains Mono"', "ui-monospace", "SFMono-Regular", "monospace"],
      },
      keyframes: {
        reveal: {
          "0%": { opacity: "0.6", transform: "scale(0.96)" },
          "60%": { opacity: "1", transform: "scale(1.02)" },
          "100%": { opacity: "1", transform: "scale(1)" },
        },
      },
      animation: {
        reveal: "reveal 0.35s ease forwards",
      },
    },
  },
  plugins: [],
};
