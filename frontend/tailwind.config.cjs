/** @type {import('tailwindcss').Config} */

// ═══════════════════════════════════════════════════════════════════════════
// GTV Media Sales — Design tokens (source de vérité unique)
// Les palettes Tailwind historiques (slate, gray, blue, emerald, amber, red…)
// sont remappées sur la palette de marque : tout l'existant s'aligne.
// ═══════════════════════════════════════════════════════════════════════════

// Neutres légèrement bleutés (texte, bordures, fonds)
const ink = {
  50: '#F6F7F9',
  100: '#EEF0F4',
  200: '#DFE3EA',
  300: '#C5CBD6',
  400: '#8C95A6',
  500: '#636D80',
  600: '#4A5366',
  700: '#363E4E',
  800: '#232A37',
  900: '#151A24',
  950: '#0B0F17',
};

// Bleu GTV — actions, liens, sélection
const brand = {
  50: '#EEF4FC',
  100: '#DAE6F7',
  200: '#B5CDEF',
  300: '#80A9E0',
  400: '#4180CD',
  500: '#1868C3',
  600: '#0055B8',
  700: '#00479B',
  800: '#00387D',
  900: '#062B5E',
  950: '#071B3A',
};

// Vert GTV — succès, validé, payé
const success = {
  50: '#ECF7F0',
  100: '#D2EDDC',
  200: '#A6DABA',
  300: '#6FC190',
  400: '#34A866',
  500: '#0E9A4C',
  600: '#008A3D',
  700: '#006F33',
  800: '#0A582B',
  900: '#0B4825',
};

// Ocre (dérivé du jaune GTV) — attente, attention
const warning = {
  50: '#FDF8E8',
  100: '#FAEDC4',
  200: '#F3D88D',
  300: '#E9BE52',
  400: '#DCA526',
  500: '#C98B0E',
  600: '#A87008',
  700: '#87580B',
  800: '#6B450F',
  900: '#57390F',
};

// Rouge brique — erreur, retard, suppression
const danger = {
  50: '#FDF1F0',
  100: '#FADCD9',
  200: '#F3B8B2',
  300: '#E98B81',
  400: '#DC5F53',
  500: '#C94236',
  600: '#B03126',
  700: '#91271F',
  800: '#77221C',
  900: '#621F1A',
};

// Prune discrète — statut secondaire
const plum = {
  50: '#F5F2FA',
  100: '#EAE4F5',
  200: '#D4C8EA',
  300: '#B7A3DA',
  400: '#957BC6',
  500: '#7A5DB0',
  600: '#654A96',
  700: '#523C7A',
  800: '#433264',
  900: '#382A52',
};

module.exports = {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        ink,
        brand,
        success,
        warning,
        danger,
        info: brand,
        navy: { DEFAULT: '#071B3A', 700: '#0D2B56', 800: '#0A2248', 900: '#071B3A', 950: '#04122A' },
        gtv: {
          blue: '#0055B8',
          'blue-dark': '#00387D',
          'blue-light': '#4180CD',
          navy: '#071B3A',
          green: '#009A44',
          yellow: '#FCD116',
        },
        // Remappage des palettes historiques → palette de marque
        slate: ink,
        gray: ink,
        zinc: ink,
        neutral: ink,
        blue: brand,
        sky: brand,
        indigo: brand,
        emerald: success,
        green: success,
        teal: success,
        amber: warning,
        yellow: warning,
        orange: warning,
        red: danger,
        rose: danger,
        violet: plum,
        purple: plum,
      },
      fontFamily: {
        sans: ['"IBM Plex Sans"', 'system-ui', '-apple-system', '"Segoe UI"', 'sans-serif'],
        mono: ['"IBM Plex Mono"', 'ui-monospace', 'SFMono-Regular', 'Consolas', 'monospace'],
      },
      fontSize: {
        '2xs': ['0.6875rem', { lineHeight: '1rem' }],
      },
      borderRadius: {
        sm: '4px',
        DEFAULT: '6px',
        md: '6px',
        lg: '8px',
        xl: '10px',
        '2xl': '12px',
        '3xl': '16px',
      },
      boxShadow: {
        xs: '0 1px 1px rgba(11,15,23,.04)',
        sm: '0 1px 2px rgba(11,15,23,.06), 0 1px 1px rgba(11,15,23,.03)',
        DEFAULT: '0 1px 3px rgba(11,15,23,.07), 0 1px 2px rgba(11,15,23,.04)',
        md: '0 4px 12px -2px rgba(11,15,23,.08), 0 2px 4px -2px rgba(11,15,23,.05)',
        lg: '0 12px 28px -6px rgba(11,15,23,.12), 0 4px 8px -4px rgba(11,15,23,.06)',
        xl: '0 20px 40px -12px rgba(11,15,23,.18), 0 6px 12px -6px rgba(11,15,23,.08)',
        '2xl': '0 28px 60px -16px rgba(7,27,58,.30)',
      },
      transitionTimingFunction: {
        'out-soft': 'cubic-bezier(.2,.7,.2,1)',
      },
      keyframes: {
        'enter-up': {
          from: { opacity: '0', transform: 'translateY(6px)' },
          to: { opacity: '1', transform: 'translateY(0)' },
        },
      },
      animation: {
        'enter-up': 'enter-up .24s cubic-bezier(.2,.7,.2,1) both',
      },
    },
  },
  plugins: [],
};
