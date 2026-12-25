/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        forest: { 950: "#0F2E1C", 900: "#14412A", 800: "#1B5136", 700: "#246B45", 600: "#2E8556" },
        leaf: { 500: "#4BA463", 400: "#6DBB82", 200: "#C9E6D0", 100: "#E3F2E6" },
        cream: { 50: "#FBFBF6", 100: "#F3F5EA", 200: "#E8ECD9" },
        wheat: { 500: "#C9962B", 400: "#DDA63A", 100: "#F8EDD0" },
        bark: { 600: "#7A5A3C", 400: "#A88660" },
        alert: { 600: "#B3382C", 100: "#FBE6E3" },
      },
      fontFamily: {
        display: ['"Fraunces"', "Georgia", "serif"],
        body: ['"Public Sans"', "system-ui", "sans-serif"],
      },
    },
  },
  plugins: [],
};
