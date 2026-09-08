import { notFound } from "next/navigation";
import Checkout from "./checkout";

export default async function PaymentPage({ params }: { params: Promise<{ publicOrderId: string }> }) {
  const { publicOrderId } = await params;
  if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(publicOrderId)) notFound();
  return <Checkout publicId={publicOrderId} />;
}
