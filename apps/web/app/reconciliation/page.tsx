import ReconciliationDesk from "./reconciliation-desk";

export const metadata = {
  title: "Reconciliation · Trinol Payment",
  description: "Review and resolve device-observed payment evidence.",
};

export default function ReconciliationPage() {
  return <ReconciliationDesk />;
}
