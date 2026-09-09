<?php

declare(strict_types=1);

namespace PayFlux\Laravel;

use Illuminate\Support\ServiceProvider;
use PayFlux\Client;

final class PayFluxServiceProvider extends ServiceProvider
{
    public function register(): void
    {
        $this->mergeConfigFrom(__DIR__ . '/../config/payflux.php', 'payflux');
        $this->app->singleton(Client::class, static function ($app): Client {
            $config = $app['config']['payflux'];
            return new Client((string) $config['api_key'], (string) $config['api_url']);
        });
    }

    public function boot(): void
    {
        $this->publishes([
            __DIR__ . '/../config/payflux.php' => config_path('payflux.php'),
        ], 'payflux-config');
    }
}
