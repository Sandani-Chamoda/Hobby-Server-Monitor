/** @type {import('tailwindcss').Config} */
export default {
  content: ['./src/**/*.{astro,html,js,jsx,md,mdx,svelte,ts,tsx,vue}'],
  theme: {
    extend: {
      colors: {
        app: '#0B0F14',
        surface: {
          DEFAULT: '#141A21',
          elevated: '#1C242D',
        },
        border: {
          subtle: '#2A333D',
        },
        txt: {
          primary: '#E6EAEE',
          secondary: '#9AA5B1',
          muted: '#5C6672',
        },
        accent: {
          primary: '#3DDC97',
          hover: '#2FC384',
          blue: '#5B9DFF',
        },
        status: {
          running: '#3DDC97',
          stopped: '#6B7684',
          frozen: '#5B9DFF',
          warning: '#F5B942',
          error: '#F0555A',
        }
      }
    },
  },
  plugins: [],
}