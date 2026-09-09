# PayFlux PHP SDK

Requires PHP 8.1+, JSON and cURL. Install with Composer, instantiate `PayFlux\Client`
only on the server, and pass a unique checkout/cart ID to `createOrder()` as the
idempotency key. Use `PayFlux\Webhook::verify()` on the untouched request body before
decoding or fulfilling an order. Test and live keys cannot be mixed by the API.

Until the package is published, add this repository's `packages/sdk-php` directory
as a Composer path repository and require `payflux/sdk:@dev`.

See [`examples/php`](../../examples/php) for order and webhook examples.
