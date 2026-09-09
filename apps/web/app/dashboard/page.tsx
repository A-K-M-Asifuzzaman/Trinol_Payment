import type { Metadata } from "next";
import Dashboard from "./workspace";

export const metadata: Metadata = {
  title: "Overview · Trinol Payment",
  description: "Payment operations overview.",
};

export default function DashboardPage() {
  return <Dashboard />;
}
