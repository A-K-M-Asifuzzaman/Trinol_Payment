<?php

declare(strict_types=1);

namespace PayFlux;

final class ApiException extends \RuntimeException
{
    public function __construct(
        public readonly int $status,
        public readonly string $errorCode,
        public readonly ?string $requestId = null,
    ) {
        parent::__construct($errorCode, $status);
    }
}
