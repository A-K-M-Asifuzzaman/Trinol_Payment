# Checkout design and verification

Direction: the built-in image-generation tool produced checkout-concept.png from
this brief: “Trinol Payment full checkout; white canvas, navy text, emerald primary,
pale summary panel; merchant, BDT amount, reference, expiry, test warning; four
provider choices, sender field and Continue; numbered steps and PIN/OTP reminder;
code-native controls, mobile single column, waiting/expired/offline states.”

Reference: checkout-concept.png (1505 × 1045). The concept was selected as the
implementation reference; no user design-approval pause was requested.

Codex in-app browser verification used a real local API order, receiver accounts
and cryptographically signed simulated device heartbeats. Native viewport captures
were inspected with view_image alongside the concept. Files:
checkout-desktop.png (1505 × 1045) and checkout-mobile.png (390 × 844).
The browser's full-page export produced a scaling artifact; viewport captures
replaced those exports. No Playwright-browser fallback was needed.

| Comparison | Result / adjustment |
|---|---|
| Layout | Widened to 1166px, 406px summary and 76px gap to match the reference. |
| Typography | Matched heading/amount/control hierarchy; system Arial fallback is intentional. |
| Palette | White background, cool gray panel, navy ink and #008e46 primary retained. |
| Controls | Provider radio group, visible labels, full-width action, keyboard focus states checked. |
| Copy | Merchant/amount come from API; reference and countdown vary with the real test order. |
| Responsive | Compact side-by-side reference/expiry within the mobile summary; no horizontal overflow at 390px. |
| Interaction | Provider change, invalid sender feedback, valid submit and waiting state verified in the browser. |
| Assets | UI is native HTML/CSS; no generated screenshot used as interface content. |

Above-the-fold copy diff: dynamic reference/countdown differ intentionally.
The concept's generated “or follow these simple steps” divider text was omitted
because the steps describe the same flow, not an alternative payment action.
Test warning is smaller than the concept to keep it subordinate to the form.
Mobile instructions were scrolled and checked; controls remain readable and usable.
The design was compared for fidelity with these deliberate, documented differences;
it is not claimed to be a pixel-identical raster reproduction.
