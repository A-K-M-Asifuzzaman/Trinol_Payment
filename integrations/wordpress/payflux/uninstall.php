<?php

defined('WP_UNINSTALL_PLUGIN') || exit;

delete_option('payflux_api_url');
delete_option('payflux_api_key');
delete_option('payflux_webhook_secret');
global $wpdb;
$wpdb->query("DELETE FROM {$wpdb->options} WHERE option_name LIKE 'payflux_event_%'");
