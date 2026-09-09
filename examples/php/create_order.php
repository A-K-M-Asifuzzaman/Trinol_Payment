<?php

declare(strict_types=1);

require __DIR__ . '/../../vendor/autoload.php';

use PayFlux\Client;

$key = getenv('PAYFLUX_API_KEY') ?: throw new RuntimeException('Set PAYFLUX_API_KEY');
$client = new Client($key, getenv('PAYFLUX_API_URL') ?: 'http://localhost:8000');
$order = $client->createOrder([
    'amount_minor' => 50000,
    'payment_reference' => 'INV-42',
], 'invoice-42');
echo $order['checkout_url'] . PHP_EOL;
