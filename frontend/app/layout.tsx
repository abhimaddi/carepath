import "./globals.css";
import type { Metadata } from "next";
export const metadata: Metadata = {
  title: "CarePath · Your visit, made clearer",
  description: "Know what’s happening. Know what’s next. Know who’s helping.",
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
