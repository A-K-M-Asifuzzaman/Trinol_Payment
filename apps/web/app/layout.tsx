import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Checkout · Trinol Payment",
  description: "Complete your personal MFS payment.",
  robots: { index: false, follow: false },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return <html lang="en"><body>
    <header className="site-header"><span className="wordmark">Trinol Payment</span>
      <span className="secure"><svg width="22" height="24" viewBox="0 0 24 26" fill="none" aria-hidden="true">
        <rect x="3" y="11" width="18" height="13" rx="2" stroke="currentColor" strokeWidth="1.8" />
        <path d="M7 11V7a5 5 0 0 1 10 0v4" stroke="currentColor" strokeWidth="1.8" />
      </svg><span className="checkout-context">Secure checkout</span><span className="operator-context">Operations console</span></span>
    </header>
    {children}
    <footer><p>Powered by Trinol Payment</p><p>Never share your PIN or OTP.</p></footer>
  </body></html>;
}
