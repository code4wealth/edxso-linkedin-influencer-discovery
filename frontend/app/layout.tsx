import type { Metadata } from "next";
import type { ReactNode } from "react";
import "@fontsource-variable/plus-jakarta-sans/wght.css";
import "@fontsource-variable/inter/wght.css";
import "@fontsource-variable/jetbrains-mono/wght.css";
import "./globals.css";

export const metadata: Metadata = {
  title: "EDXSO | School influencer discovery",
  description: "Rank K–12 outreach candidates from authorized data and trace scores to their sources.",
  other: { "page-type": "software", "site-kind": "software" },
  openGraph: {
    title: "EDXSO | School influencer discovery",
    description: "Rank K–12 outreach candidates and trace every score to its source.",
    type: "website",
  },
};

export default function Layout({ children }: { children: ReactNode }) {
  return <html lang="en" data-type="software" data-ground="sage"><body>{children}</body></html>;
}
