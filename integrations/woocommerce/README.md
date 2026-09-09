# WooCommerce gateway

Requires WordPress 6.4+, WooCommerce 8.0+, PHP 8.1+, and the generic PayFlux plugin.
Copy `payflux-woocommerce.php` into its own plugin directory, activate it, then enable
PayFlux under WooCommerce payment settings. API and webhook credentials stay in the
generic plugin settings.

The gateway uses the WooCommerce order ID as its idempotency key and stores only the
PayFlux order ID in order metadata. A verified, deduplicated `payment.confirmed`
webhook marks the matching order paid. The customer redirect never fulfills an
order. Test with a `pf_test_` key and simulator before changing credentials. Removing
the gateway leaves order/payment history intact; uninstall the generic plugin to
remove its settings and event markers.
