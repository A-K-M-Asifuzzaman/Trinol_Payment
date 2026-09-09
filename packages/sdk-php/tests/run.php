<?php

declare(strict_types=1);

require __DIR__ . '/../src/ApiException.php';
require __DIR__ . '/../src/Client.php';
require __DIR__ . '/../src/Webhook.php';

use PayFlux\Client;
use PayFlux\ApiException;
use PayFlux\Webhook;

$client = new Client('pf_test_example', 'https://api.test', static function ($method, $url, $headers, $body) {
    assert($method === 'POST');
    assert($url === 'https://api.test/api/v1/orders');
    assert($headers['Idempotency-Key'] === 'cart-7');
    assert($headers['Authorization'] === 'Bearer pf_test_example');
    assert(json_decode($body, true, 512, JSON_THROW_ON_ERROR)['amount_minor'] === 50000);
    return [201, '{"id":"order-1"}'];
});
assert($client->createOrder(['amount_minor' => 50000], 'cart-7')['id'] === 'order-1');
$failure = new Client('pf_test_example', 'https://api.test', static fn () => [
    403,
    '{"error":{"code":"FORBIDDEN","request_id":"req-1"}}',
]);
try {
    $failure->listOrders();
    throw new RuntimeException('API error accepted');
} catch (ApiException $exception) {
    assert($exception->status === 403);
    assert($exception->errorCode === 'FORBIDDEN');
    assert($exception->requestId === 'req-1');
}

$body = '{"event_id":"evt-1","event_type":"payment.confirmed"}';
$timestamp = '2000';
$secret = 'whsec_example';
$headers = [
    'PayFlux-Timestamp' => $timestamp,
    'PayFlux-Signature' => 'v1=' . hash_hmac('sha256', $timestamp . '.' . $body, $secret),
];
assert(Webhook::verify($body, $headers, $secret, 300, 2001)['event_id'] === 'evt-1');
try {
    Webhook::verify($body . ' ', $headers, $secret, 300, 2001);
    throw new RuntimeException('Tampered body accepted');
} catch (UnexpectedValueException) {
}
try {
    Webhook::verify($body, $headers, $secret, 300, 2400);
    throw new RuntimeException('Stale webhook accepted');
} catch (UnexpectedValueException) {
}

echo "PHP SDK checks passed\n";
