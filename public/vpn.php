<?php

declare(strict_types=1);

ini_set('display_errors', '0');
require_once __DIR__ . '/bootstrap.php';

function vpnError(int $status): void
{
    http_response_code($status);
    header('Content-Type: application/xml; charset=UTF-8');
    echo '<error>VPN unavailable</error>';
    exit;
}

// All relative names are fixed or derived from the validated MAC.
function vpnRead(string $base, string $name, int $error = 503): string
{
    $path = "$base/$name";
    if (realpath($path) !== $path || !is_file($path)) {
        vpnError($error);
    }
    $bytes = file_get_contents($path, false, null, 0, 262145);
    if ($bytes === false || $bytes === '' || strlen($bytes) > 262144) {
        vpnError(503);
    }
    return $bytes;
}

function vpnFiles(string $base, string $mac): array
{
    $pass = vpnRead($base, "pass/$mac.txt", 404);
    if (!preg_match('/\A[^\r\n\x00]+\r?\n[^\r\n\x00]+(?:\r?\n)?\z/', $pass)) {
        vpnError(503);
    }
    $prefix = '';
    if (file_exists("$base/clients/$mac") || is_link("$base/clients/$mac")) {
        $prefix = "clients/$mac/";
    }
    return [
        'vpn.cnf' => vpnRead($base, 'vpn.cnf'),
        'ca.crt' => vpnRead($base, 'ca.crt'),
        'client.crt' => vpnRead($base, $prefix . 'client.crt'),
        'client.key' => vpnRead($base, $prefix . 'client.key'),
        'ta.key' => vpnRead($base, 'ta.key'),
        'pass.txt' => $pass,
    ];
}

// POSIX ustar, fixed ASCII names and metadata. No temporary files.
function vpnTar(array $files): string
{
    $tar = '';
    foreach ($files as $name => $data) {
        $size = strlen($data);
        $header = str_pad($name, 100, "\0")
            . sprintf("%07o\0%07o\0%07o\0%011o\0%011o\0", 0600, 0, 0, $size, 0)
            . "        0" . str_repeat("\0", 100) . "ustar\00000";
        $header = str_pad($header, 512, "\0");
        $sum = array_sum(unpack('C*', $header));
        $tar .= substr_replace($header, sprintf("%06o\0 ", $sum), 148, 8)
            . $data . str_repeat("\0", (512 - $size % 512) % 512);
    }
    return $tar . str_repeat("\0", 1024);
}

function vpnServe(bool $download): void
{
    header('Cache-Control: no-store, private');
    header('X-Content-Type-Options: nosniff');
    if (!in_array($_SERVER['HTTPS'] ?? '', ['on', '1'], true)) {
        vpnError(403);
    }
    if ($_SERVER['REQUEST_METHOD'] !== 'GET') {
        header('Allow: GET');
        vpnError(405);
    }
    $token = $_GET['token'] ?? null;
    $mac = is_string($token) ? strtoupper(str_replace([':', '-'], '', $token)) : '';
    if (!preg_match('/\A[0-9A-F]{12}\z/', $mac)) {
        vpnError(400);
    }
    snomMaintenanceGuard('vpn');
    clearstatcache(true);
    $base = dirname(__DIR__) . '/config/vpn';
    if (realpath($base) !== $base) {
        vpnError(503);
    }
    if ($download) {
        // Only trust the peer address supplied by the web server.
        $allowed = trim(vpnRead($base, "pass/$mac.ip", 403));
        $peer = $_SERVER['REMOTE_ADDR'] ?? '';
        if (!filter_var($allowed, FILTER_VALIDATE_IP) || !filter_var($peer, FILTER_VALIDATE_IP)
            || inet_pton($allowed) !== inet_pton($peer)) {
            vpnError(403);
        }
    }
    $files = vpnFiles($base, $mac);
    $version = hash('sha256', serialize($files));
    $state = "$base/state";
    $marker = "$state/$mac";
    if (realpath($state) !== $state || is_link($marker)) {
        vpnError(503);
    }
    umask(0077);
    $lock = fopen($marker, 'c+');
    if (!$lock || !flock($lock, LOCK_EX)) {
        vpnError(503);
    }
    if (!$download) {
        $last = stream_get_contents($lock, 100);
        $current = $last === $version && filemtime($marker) > time() - 86400;
        fclose($lock);
        header('Content-Type: application/xml; charset=UTF-8');
        $xml = new DOMDocument('1.0', 'UTF-8');
        $root = $xml->appendChild($xml->createElement('phone-settings'));
        $settings = ['vpn_on' => 'on'];
        if (!$current) {
            $settings['vpn_tarball_url'] = "https://snom.dataklo.de/vpn-download.php?token=$mac";
        }
        foreach ($settings as $key => $value) {
            $node = $root->appendChild($xml->createElement($key));
            $node->setAttribute('perm', 'R');
            $node->appendChild($xml->createTextNode($value));
        }
        echo $xml->saveXML();
        return;
    }

    $tar = vpnTar($files);
    header('Content-Type: application/x-tar');
    header('Content-Disposition: attachment; filename="vpnclient-' . $mac . '.tar"');
    header('Content-Length: ' . strlen($tar));
    echo $tar;
    if (ob_get_level() > 0) {
        ob_flush();
    }
    flush();
    // Best effort only. HTTP delivery cannot confirm installation on the phone.
    if (connection_status() === CONNECTION_NORMAL && ftruncate($lock, 0)) {
        rewind($lock);
        fwrite($lock, $version);
    }
    fclose($lock);
}
