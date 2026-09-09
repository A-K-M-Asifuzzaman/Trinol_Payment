<?php

declare(strict_types=1);

require __DIR__ . '/../../vendor/autoload.php';

use PayFlux\Webhook;

$secret = getenv('PAYFLUX_WEBHOOK_SECRET') ?: throw new RuntimeException('Set PAYFLUX_WEBHOOK_SECRET');
$body = file_get_contents('php://input');
$event = Webhook::verify($body === false ? '' : $body, getallheaders(), $secret);

if ($event['event_type'] === 'payment.confirmed') {
    // Insert event_id into a UNIQUE column and fulfill in the same database transaction.
}
http_response_code(204);
