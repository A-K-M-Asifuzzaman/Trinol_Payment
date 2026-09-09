<?php

declare(strict_types=1);

namespace PayFlux;

final class Client
{
    /** @param null|callable(string,string,array<string,string>,?string):array{int,string} $transport */
    public function __construct(
        private readonly string $apiKey,
        private readonly string $baseUrl = 'http://localhost:8000',
        private $transport = null,
    ) {
        if (!str_starts_with($apiKey, 'pf_test_') && !str_starts_with($apiKey, 'pf_live_')) {
            throw new \InvalidArgumentException('A server-side PayFlux API key is required');
        }
    }

    /** @param array<string,mixed> $input @return array<string,mixed> */
    public function createOrder(array $input, string $idempotencyKey): array
    {
        return $this->request('POST', '/api/v1/orders', $input, ['Idempotency-Key' => $idempotencyKey]);
    }

    /** @return array<string,mixed> */
    public function getOrder(string $id): array
    {
        return $this->request('GET', '/api/v1/orders/' . rawurlencode($id));
    }

    /** @return list<array<string,mixed>> */
    public function listOrders(): array
    {
        return $this->request('GET', '/api/v1/orders');
    }

    /** @return list<array<string,mixed>> */
    public function listPayments(): array
    {
        return $this->request('GET', '/api/v1/payments');
    }

    /** @return array<string,mixed> */
    public function getPayment(string $id): array
    {
        return $this->request('GET', '/api/v1/payments/' . rawurlencode($id));
    }

    /** @return list<array<string,mixed>> */
    public function listTransactions(): array
    {
        return $this->request('GET', '/api/v1/transactions');
    }

    /** @return array<string,mixed> */
    public function getTransaction(string $id): array
    {
        return $this->request('GET', '/api/v1/transactions/' . rawurlencode($id));
    }

    /** @param array<string,mixed> $input @return array<string,mixed> */
    public function verifyTransaction(array $input): array
    {
        return $this->request('POST', '/api/v1/transactions/verify', $input);
    }

    /** @param array<string,mixed> $input @return array<string,mixed> */
    public function confirmTransaction(array $input): array
    {
        return $this->request('POST', '/api/v1/transactions/confirm', $input);
    }

    /** @param list<string> $events @return array<string,mixed> */
    public function createWebhook(string $url, array $events): array
    {
        return $this->request('POST', '/api/v1/webhooks', ['url' => $url, 'subscribed_events' => $events]);
    }

    /** @return list<array<string,mixed>> */
    public function listWebhooks(): array
    {
        return $this->request('GET', '/api/v1/webhooks');
    }

    /** @param array<string,mixed>|null $body @param array<string,string> $headers @return array<mixed> */
    private function request(string $method, string $path, ?array $body = null, array $headers = []): array
    {
        $url = rtrim($this->baseUrl, '/') . $path;
        $encoded = $body === null ? null : json_encode($body, JSON_THROW_ON_ERROR);
        $headers += ['Authorization' => 'Bearer ' . $this->apiKey, 'Content-Type' => 'application/json'];
        [$status, $raw] = $this->transport
            ? ($this->transport)($method, $url, $headers, $encoded)
            : $this->curl($method, $url, $headers, $encoded);
        $decoded = json_decode($raw, true, 512, JSON_THROW_ON_ERROR);
        if ($status >= 400) {
            throw new ApiException(
                $status,
                (string) ($decoded['error']['code'] ?? 'API_ERROR'),
                isset($decoded['error']['request_id']) ? (string) $decoded['error']['request_id'] : null,
            );
        }
        if (!is_array($decoded)) {
            throw new \UnexpectedValueException('PayFlux returned an invalid response');
        }
        return $decoded;
    }

    /** @param array<string,string> $headers @return array{int,string} */
    private function curl(string $method, string $url, array $headers, ?string $body): array
    {
        $handle = curl_init($url);
        if ($handle === false) {
            throw new \RuntimeException('Could not initialize HTTP client');
        }
        curl_setopt_array($handle, [
            CURLOPT_CUSTOMREQUEST => $method,
            CURLOPT_HTTPHEADER => array_map(fn ($name, $value) => "$name: $value", array_keys($headers), $headers),
            CURLOPT_POSTFIELDS => $body,
            CURLOPT_RETURNTRANSFER => true,
            CURLOPT_TIMEOUT => 15,
        ]);
        $raw = curl_exec($handle);
        if (!is_string($raw)) {
            $message = curl_error($handle);
            curl_close($handle);
            throw new \RuntimeException('PayFlux request failed: ' . $message);
        }
        $status = (int) curl_getinfo($handle, CURLINFO_RESPONSE_CODE);
        curl_close($handle);
        return [$status, $raw];
    }
}
