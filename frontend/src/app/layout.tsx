import type { Metadata } from "next";
import { Inter, Newsreader, Noto_Sans_Devanagari, JetBrains_Mono } from "next/font/google";
import "./globals.css";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });
const newsreader = Newsreader({ subsets: ["latin"], variable: "--font-serif" });
const devanagari = Noto_Sans_Devanagari({ subsets: ["devanagari"], variable: "--font-devanagari" });
const jetbrains = JetBrains_Mono({ subsets: ["latin"], variable: "--font-mono" });

export const metadata: Metadata = {
  title: "Indus Clause — Evidence-linked drafting, branching, and review.",
  description: "Collaborative legal workspace with strict RBAC, evidence-linked drafting, Git-style merge review, and AI rewrite.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className={`${inter.variable} ${newsreader.variable} ${devanagari.variable} ${jetbrains.variable}`}>
      <body className="bg-white text-[#111827] antialiased font-sans">{children}</body>
    </html>
  );
}
