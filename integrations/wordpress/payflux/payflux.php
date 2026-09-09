<?php
/**
 * Plugin Name: PayFlux
 * Description: Server-side hosted checkout and verified webhooks for PayFlux.
 * Version: 0.1.0
 * Requires PHP: 8.1
 */

defined('ABSPATH') || exit;

function payflux_setting(string $name): string
{
    return trim((string) get_option('payflux_' . $name, ''));
}

/** @param array<string,mixed> $payload @return array<string,mixed>|WP_Error */
function payflux_api_request(string $path, array $payload, string $idempotency_key)
{
    $key = payflux_setting('api_key');
    if (!str_starts_with($key, 'pf_test_') && !str_starts_with($key, 'pf_live_')) {
        return new WP_Error('payflux_configuration', 'PayFlux API key is not configured.');
    }
    $response = wp_remote_post(rtrim(payflux_setting('api_url'), '/') . $path, [
        'timeout' => 15,
        'headers' => [
            'Authorization' => 'Bearer ' . $key,
            'Content-Type' => 'application/json',
            'Idempotency-Key' => $idempotency_key,
        ],
        'body' => wp_json_encode($payload),
    ]);
    if (is_wp_error($response)) {
        return $response;
    }
    $body = json_decode(wp_remote_retrieve_body($response), true);
    if (wp_remote_retrieve_response_code($response) >= 400 || !is_array($body)) {
        $code = is_array($body) ? ($body['error']['code'] ?? 'API_ERROR') : 'API_ERROR';
        return new WP_Error('payflux_api', sanitize_key((string) $code));
    }
    return $body;
}

/** @param array<string,mixed> $payload @return array<string,mixed>|WP_Error */
function payflux_create_order(array $payload, string $idempotency_key)
{
    return payflux_api_request('/api/v1/orders', $payload, $idempotency_key);
}

function payflux_shortcode(array $attributes): string
{
    $attributes = shortcode_atts(['amount_minor' => '', 'reference' => ''], $attributes);
    $amount = filter_var($attributes['amount_minor'], FILTER_VALIDATE_INT);
    if (!$amount || $amount < 1) {
        return '<p>' . esc_html__('PayFlux checkout is unavailable.', 'payflux') . '</p>';
    }
    if ($_SERVER['REQUEST_METHOD'] !== 'POST' || !isset($_POST['payflux_nonce'], $_POST['payflux_attempt']) ||
        !wp_verify_nonce(sanitize_text_field(wp_unslash($_POST['payflux_nonce'])), 'payflux_checkout')) {
        return '<form method="post">' . wp_nonce_field('payflux_checkout', 'payflux_nonce', true, false) .
            '<input type="hidden" name="payflux_attempt" value="' . esc_attr(wp_generate_uuid4()) . '">' .
            '<button type="submit">' . esc_html__('Pay with PayFlux', 'payflux') . '</button></form>';
    }
    $attempt = sanitize_text_field(wp_unslash($_POST['payflux_attempt']));
    if (!wp_is_uuid($attempt)) {
        return '<p>' . esc_html__('Could not start checkout. Please try again.', 'payflux') . '</p>';
    }
    $key = 'wordpress-' . $attempt;
    $order = payflux_create_order([
        'amount_minor' => $amount,
        'payment_reference' => sanitize_text_field($attributes['reference']),
    ], $key);
    if (is_wp_error($order) || empty($order['checkout_url'])) {
        return '<p>' . esc_html__('Could not start checkout. Please try again.', 'payflux') . '</p>';
    }
    return '<p><a class="button" rel="nofollow" href="' . esc_url($order['checkout_url']) . '">' .
        esc_html__('Continue to secure checkout', 'payflux') . '</a></p>';
}
add_shortcode('payflux_checkout', 'payflux_shortcode');

function payflux_verify_webhook(WP_REST_Request $request): WP_REST_Response
{
    $timestamp = $request->get_header('payflux-timestamp');
    $signature = $request->get_header('payflux-signature');
    $secret = payflux_setting('webhook_secret');
    $body = $request->get_body();
    if (!str_starts_with($secret, 'whsec_') || !ctype_digit($timestamp) || abs(time() - (int) $timestamp) > 300 ||
        !preg_match('/\Av1=([a-f0-9]{64})\z/i', $signature, $matches) ||
        !hash_equals(hash_hmac('sha256', $timestamp . '.' . $body, $secret), strtolower($matches[1]))) {
        return new WP_REST_Response(['error' => 'invalid_signature'], 400);
    }
    $event = json_decode($body, true);
    if (!is_array($event) || empty($event['event_id']) || empty($event['event_type'])) {
        return new WP_REST_Response(['error' => 'invalid_event'], 400);
    }
    $event_key = 'payflux_event_' . hash('sha256', (string) $event['event_id']);
    if (add_option($event_key, time(), '', false)) {
        do_action('payflux_' . sanitize_key(str_replace('.', '_', (string) $event['event_type'])), $event);
    }
    return new WP_REST_Response(null, 204);
}

add_action('rest_api_init', static function (): void {
    register_rest_route('payflux/v1', '/webhook', [
        'methods' => 'POST',
        'callback' => 'payflux_verify_webhook',
        'permission_callback' => '__return_true',
    ]);
});

add_action('admin_init', static function (): void {
    register_setting('payflux', 'payflux_api_url', ['sanitize_callback' => 'esc_url_raw']);
    foreach (['api_key', 'webhook_secret'] as $name) {
        register_setting('payflux', 'payflux_' . $name, ['sanitize_callback' => 'sanitize_text_field']);
    }
});

add_action('admin_menu', static function (): void {
    add_options_page('PayFlux', 'PayFlux', 'manage_options', 'payflux', static function (): void {
        ?>
        <div class="wrap"><h1>PayFlux</h1><form method="post" action="options.php">
        <?php settings_fields('payflux'); ?>
        <table class="form-table">
            <tr><th>API URL</th><td><input class="regular-text" name="payflux_api_url" value="<?php echo esc_attr(payflux_setting('api_url')); ?>"></td></tr>
            <tr><th>API key</th><td><input class="regular-text" type="password" autocomplete="off" name="payflux_api_key" value="<?php echo esc_attr(payflux_setting('api_key')); ?>"></td></tr>
            <tr><th>Webhook secret</th><td><input class="regular-text" type="password" autocomplete="off" name="payflux_webhook_secret" value="<?php echo esc_attr(payflux_setting('webhook_secret')); ?>"></td></tr>
        </table><?php submit_button(); ?></form></div>
        <?php
    });
});

register_activation_hook(__FILE__, static function (): void {
    add_option('payflux_api_url', 'http://localhost:8000');
});
