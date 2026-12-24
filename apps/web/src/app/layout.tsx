import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import { Suspense, type ReactNode } from "react";

import "./globals.css";

import { AppFrame } from "@/components/shell/app-frame";
import { StudioProvider } from "@/state/studio";

const archivo = localFont({
  src: "../../node_modules/@fontsource-variable/archivo/files/archivo-latin-wdth-normal.woff2",
  variable: "--font-archivo",
  weight: "100 900",
  declarations: [{ prop: "font-stretch", value: "62% 125%" }],
});

export const metadata: Metadata = {
  title: { default: "Unspent Studio", template: "%s · Unspent Studio" },
  description: "Vertical videos from the Colab compute units you already pay for.",
};

export const viewport: Viewport = { themeColor: "#181818" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={archivo.variable}>
      <body className="bg-background text-foreground">
        <StudioProvider>
          {/* The open project is in the query string, which a static page only knows in the browser. */}
          <Suspense>
            <AppFrame>{children}</AppFrame>
          </Suspense>
        </StudioProvider>
      </body>
    </html>
  );
}
