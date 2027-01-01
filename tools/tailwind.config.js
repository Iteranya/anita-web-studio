/** Dev-time build config for the Studio chrome (not needed at runtime). */
module.exports = {
  content: [
    "./static/anita/**/*.html",
    "./static/anita/**/*.js",
    "./static/auth/**/*.html",
    "./static/auth/**/*.js",
    "./static/raw/**/*.html",
    "./static/raw/**/*.js",
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Nunito", "sans-serif"],
      },
      colors: {
        anita: {
          50: "#f0f9ff",
          100: "#e0f2fe",
          500: "#0ea5e9",
          600: "#0284c7",
          900: "#0c4a6e",
        },
      },
    },
  },
  plugins: [],
};
