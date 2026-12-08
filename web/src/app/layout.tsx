import type { Metadata } from "next";
import "./globals.css";
export const metadata: Metadata = {
  title: "ScreenPilot",
  description: "Connect to your paired computers.",
  icons: { icon: "/pilot.svg" },
};
export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
