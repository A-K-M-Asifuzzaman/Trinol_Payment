import type { Metadata } from "next";
import "./styles.css";

export const metadata: Metadata = {
  title: "PayFlux merchant example",
  description: "Server-side order creation and signed webhook handling",
};

export default function Layout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
