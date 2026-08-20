/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        brand: {
          50: '#f4f6fa',
          100: '#e9edf5',
          200: '#ccd6e6',
          300: '#a2b4cd',
          400: '#718eb2',
          500: '#4e7099',
          600: '#3d587c',
          700: '#324765',
          800: '#2b3c54',
          900: '#283547',
          950: '#1a2230',
        }
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', 'sans-serif'],
      }
    },
  },
  plugins: [],
}
