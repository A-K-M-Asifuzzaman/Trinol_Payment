# Codex Guide — Plugins, Modules & SDK Ecosystem

Core rule: plugins are thin integrations over the public Trinol Payment API. They must not implement a second payment engine.

P1 priority:
1. WooCommerce plugin
2. Generic WordPress plugin
3. Laravel/PHP package
4. PHP integration examples

P2:
- WHMCS module
- Perfex CRM plugin
- Shopify integration where permitted

Every integration must:
- keep API secrets server-side
- support test/live keys
- create hosted checkout/order server-side
- verify signed webhook and/or server-side order query
- use idempotent fulfillment
- never fulfill from browser redirect alone
- expose safe diagnostics
- redact secrets

Include compatibility docs, installation, configuration, webhook setup, test-mode walkthrough and uninstall behavior.
