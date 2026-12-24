import coreWebVitals from "eslint-config-next/core-web-vitals";
import typescript from "eslint-config-next/typescript";

const config = [
  { ignores: [".next/", "out/", "next-env.d.ts", "playwright-report/", "test-results/"] },
  ...coreWebVitals,
  ...typescript,
  {
    rules: {
      "no-console": "error",
      // Frames come from the local server and are already the right size.
      "@next/next/no-img-element": "off",
    },
  },
];

export default config;
