<?php
/**
 * Plugin Name: PayFlux for WooCommerce
 * Description: Hosted PayFlux checkout gateway for WooCommerce.
 * Version: 0.1.0
 * Requires Plugins: payflux, woocommerce
 * Requires PHP: 8.1
 */

defined('ABSPATH') || exit;

add_filter('woocommerce_payment_gateways', static function (array $gateways): array {
    $gateways[] = 'WC_Gateway_PayFlux';
    return $gateways;
});

add_action('plugins_loaded', static function (): void {
    if (!class_exists('WC_Payment_Gateway') || !function_exists('payflux_create_order')) {
        return;
    }
    final class WC_Gateway_PayFlux extends WC_Payment_Gateway
    {
        public function __construct()
        {
            $this->id = 'payflux';
            $this->method_title = 'PayFlux';
            $this->method_description = 'Pay through the hosted PayFlux checkout.';
            $this->has_fields = false;
            $this->init_form_fields();
            $this->init_settings();
            $this->title = (string) $this->get_option('title', 'PayFlux');
            add_action('woocommerce_update_options_payment_gateways_' . $this->id, [$this, 'process_admin_options']);
        }

        public function init_form_fields(): void
        {
            $this->form_fields = [
                'enabled' => ['title' => 'Enable', 'type' => 'checkbox', 'label' => 'Enable PayFlux', 'default' => 'no'],
                'title' => ['title' => 'Title', 'type' => 'text', 'default' => 'Mobile payment'],
            ];
        }

        public function process_payment($order_id): array
        {
            $order = wc_get_order($order_id);
            if (!$order || get_woocommerce_currency() !== 'BDT') {
                wc_add_notice('PayFlux requires BDT currency.', 'error');
                return ['result' => 'failure'];
            }
            $payflux = payflux_create_order([
                'amount_minor' => (int) round((float) $order->get_total() * 100),
                'payment_reference' => (string) $order->get_order_number(),
                'description' => 'WooCommerce order ' . $order->get_order_number(),
            ], 'woocommerce-' . $order->get_id());
            if (is_wp_error($payflux) || empty($payflux['checkout_url']) || empty($payflux['id'])) {
                wc_add_notice('Payment could not be started. Please try again.', 'error');
                return ['result' => 'failure'];
            }
            $order->update_meta_data('_payflux_order_id', sanitize_text_field($payflux['id']));
            $order->save();
            return ['result' => 'success', 'redirect' => esc_url_raw($payflux['checkout_url'])];
        }
    }
});

add_action('payflux_payment_confirmed', static function (array $event): void {
    $payflux_order_id = $event['payment']['order_id'] ?? null;
    if (!is_string($payflux_order_id)) {
        return;
    }
    $orders = wc_get_orders(['limit' => 1, 'meta_key' => '_payflux_order_id', 'meta_value' => $payflux_order_id]);
    $order = $orders[0] ?? null;
    if ($order && !$order->is_paid()) {
        $order->payment_complete((string) ($event['payment']['id'] ?? ''));
        $order->add_order_note('PayFlux payment confirmed by signed webhook.');
    }
});
