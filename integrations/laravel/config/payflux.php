<?php

return [
    'api_url' => env('PAYFLUX_API_URL', 'http://localhost:8000'),
    'api_key' => env('PAYFLUX_API_KEY'),
    'webhook_secret' => env('PAYFLUX_WEBHOOK_SECRET'),
];
