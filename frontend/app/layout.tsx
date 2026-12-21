import type { Metadata, Viewport } from "next";
import { Manrope } from "next/font/google";
import "./globals.css";
import { Layout } from "@/components/ui";

const manrope = Manrope({ subsets: ["latin"], variable: "--font-manrope", display: "swap" });

export const metadata: Metadata = {
  title: { default: "OpsMind AI — Restaurant Operations Intelligence", template: "%s · OpsMind AI" },
  description: "Restaurant operations intelligence: sales analytics, demand forecasting and AI recommendations.",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  themeColor: "#191B19",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={`${manrope.variable} h-full`}>
      <body className="h-full overflow-hidden bg-background font-body text-foreground">
        <Layout>{children}</Layout>
      </body>
    </html>
  );
}
