import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "DealMind | Revenue Intelligence",
  description: "Memory-powered sales intelligence for customer relationships and deals.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
