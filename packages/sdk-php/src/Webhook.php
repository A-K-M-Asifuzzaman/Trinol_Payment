<?php

declare(strict_types=1);

namespace PayFlux;

final class Webhook
{
    /** @param array<string,string|string[]> $headers @return array<string,mixed> */
    public static function verify(
        string $rawBody,
        array $headers,
        string $secret,
        int $toleranceSeconds = 300,
        ?int $now = null,
    ): array {
        $normalized = array_change_key_case($headers, CASE_LOWER);
        $timestamp = self::first($normalized['payflux-timestamp'] ?? null);
        $signature = self::first($normalized['payflux-signature'] ?? null);
        if ($timestamp === null || !ctype_digit($timestamp) || !preg_match('/\Av1=([a-f0-9]{64})\z/i', $signature ?? '', $matches)) {
            throw new \UnexpectedValueException('Invalid PayFlux webhook headers');
        }
        if (abs(($now ?? time()) - (int) $timestamp) > $toleranceSeconds) {
            throw new \UnexpectedValueException('Stale PayFlux webhook');
        }
        $expected = hash_hmac('sha256', $timestamp . '.' . $rawBody, $secret);
        if (!hash_equals($expected, strtolower($matches[1]))) {
            throw new \UnexpectedValueException('Invalid PayFlux signature');
        }
        $event = json_decode($rawBody, true, 512, JSON_THROW_ON_ERROR);
        if (!is_array($event) || !is_string($event['event_id'] ?? null) || !is_string($event['event_type'] ?? null)) {
            throw new \UnexpectedValueException('Invalid PayFlux event');
        }
        return $event;
    }

    /** @param string|string[]|null $value */
    private static function first(string|array|null $value): ?string
    {
        return is_array($value) ? ($value[0] ?? null) : $value;
    }
}
