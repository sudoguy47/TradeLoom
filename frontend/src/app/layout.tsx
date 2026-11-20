import type { Metadata, Viewport } from "next";
import Providers from "@/components/Providers";
import "./globals.css";

export const metadata: Metadata = {
  title: {
    default: "TradeLoom UCP-600 — Trade Finance Document Auditing",
    template: "%s · TradeLoom UCP-600",
  },
  description:
    "AI-assisted auditing of Letters of Credit, Commercial Invoices and Packing Lists. Evidence-backed cross-document discrepancy detection against UCP 600 / ISBP rules, with human-in-the-loop review.",
  robots: { index: false, follow: false },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark bg-[#08090a]">
      <body className="bg-[#08090a] text-[#f7f8f8]">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
