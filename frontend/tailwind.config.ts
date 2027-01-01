import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        raft: "#D7192D",
        "raft-deep": "#8E0E1C",
        ink: "#2A1215",
        blush: "#FDF1F2",
        panel: "#FFFFFF",
      },
      fontFamily: {
        sans: ["Poppins", "system-ui", "sans-serif"],
      },
      minHeight: { touch: "44px" },
      minWidth: { touch: "44px" },
    },
  },
  plugins: [],
};
export default config;