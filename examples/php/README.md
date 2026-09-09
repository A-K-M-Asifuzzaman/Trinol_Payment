# PHP examples

Add `../../packages/sdk-php` as a Composer path repository and run
`composer require payflux/sdk:@dev`. Keep credentials in environment variables, then
use `create_order.php` server-side. Configure `webhook.php` as the HTTPS webhook
endpoint and replace its comment with a database transaction that inserts the stable
event ID once and fulfills the corresponding order. Never expose an API key in HTML
or fulfill from a browser redirect.
